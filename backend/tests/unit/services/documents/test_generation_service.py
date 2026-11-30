"""Unit tests 1.4.6: GenerationService.plan — pure preview, no writes."""

from dataclasses import replace
from datetime import date
from typing import cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents import DocumentStatus, MaterialRole, PartDraft, PartStatus, SourceType
from src.app.contracts.documents.generation import GenerationAnswers, GenerationCommand
from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.core.settings.app import AppSettings
from src.app.core.settings.processing import ProcessingSettings
from src.app.core.settings.smtp import SMTPSettings
from src.app.exceptions.documents import DocumentNotFoundError, DocumentNotReadyError
from src.app.exceptions.quota import QuotaExceededError
from src.app.exceptions.tasks import TaskDispatchError
from src.app.ingest.part_planner import DocumentPartPlanner
from src.app.ingest.splitting import SplitLimits
from src.app.ingest.tokens import TokenCounter
from src.app.interfaces.storage.object_storage_client import StorageBucket
from src.app.services.documents.generation_service import GenerationService
from src.app.services.notifications.notification_service import NotificationService
from src.app.services.quota.quota_ledger import QuotaLedger
from tests.support.fakes.core.clock import FixedClock
from tests.support.fakes.db.session import FakeSession
from tests.support.fakes.notifications.claims import FakeNotificationClaims
from tests.support.fakes.notifications.email_sender import FakeEmailSender
from tests.support.fakes.repositories.documents import (
    FakeDocumentPartRepository,
    FakeDocumentRepository,
    FakeUserMaterialRepository,
)
from tests.support.fakes.repositories.quota import FakeGenerationLedgerRepository
from tests.support.fakes.repositories.users import FakeUserRepository
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient

pytestmark = pytest.mark.unit
_DEFAULT_LIMITS = SplitLimits(15_000, 22_000)

_TREE: list[dict[str, object]] = [
    {
        "id": "topic-adaptive",
        "title": "Adaptive learning",
        "level": 1,
        "start": 0,
        "end": 1200,
        "own_tokens": 142,
        "total_tokens": 320,
        "page": 1,
        "image_ids": [],
        "children": [
            {
                "id": "topic-chunking",
                "title": "Semantic chunking",
                "level": 2,
                "start": 0,
                "end": 600,
                "own_tokens": 178,
                "total_tokens": 178,
                "page": 1,
                "image_ids": [],
                "children": [],
            }
        ],
    },
    {
        "id": "topic-quota",
        "title": "Quota and generation pipeline",
        "level": 1,
        "start": 1200,
        "end": 1800,
        "own_tokens": 96,
        "total_tokens": 96,
        "page": 2,
        "image_ids": [],
        "children": [],
    },
]


class _ParsedStorage(FakeObjectStorageClient):
    async def get_object(self, *, bucket: StorageBucket, key: str) -> bytes:
        return ("a" * 1200 + "b" * 600).encode()


def _factory(session: FakeSession) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], lambda: session)


def _ledger(users: FakeUserRepository, ledger_repo: FakeGenerationLedgerRepository) -> QuotaLedger:
    return QuotaLedger(
        users_factory=lambda _: users,
        ledger_factory=lambda _: ledger_repo,
        parts_factory=lambda _: FakeDocumentPartRepository(),
        clock=FixedClock(date(2026, 11, 14)),
    )


def _service(
    limits: SplitLimits = _DEFAULT_LIMITS,
) -> tuple[
    GenerationService,
    FakeDocumentRepository,
    FakeUserMaterialRepository,
    FakeDocumentPartRepository,
    FakeGenerationLedgerRepository,
    FakeUserRepository,
]:
    documents = FakeDocumentRepository()
    materials = FakeUserMaterialRepository()
    parts = FakeDocumentPartRepository()
    ledger_repo = FakeGenerationLedgerRepository()
    users = FakeUserRepository()
    session = FakeSession()
    service = GenerationService(
        session_factory=_factory(session),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), limits),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=FakeTaskDispatcher(),
        settings=ProcessingSettings(max_active_documents=2),
        notification_claims=FakeNotificationClaims(),
        progress_notifier=FakeProgressNotifier(),
    )
    return service, documents, materials, parts, ledger_repo, users


async def _parsed_document(
    users: FakeUserRepository,
    documents: FakeDocumentRepository,
    materials: FakeUserMaterialRepository,
    parts: FakeDocumentPartRepository,
) -> tuple[UUID, UUID]:
    owner_record = await users.create(email=f"u-{uuid4()}@example.com", password_hash="hash")
    owner = owner_record.id
    document = await documents.create(
        owner_id=owner,
        title="Introduction to adaptive learning",
        source_type=SourceType.UPLOAD,
        object_key="docs/demo/introduction.md",
        mime_type="text/markdown",
        size_bytes=4096,
        checksum="d" * 64,
    )
    await documents.set_status(document.id, DocumentStatus.PARSED)
    await documents.set_topic_tree(document.id, _TREE)
    await materials.create(user_id=owner, document_id=document.id, role=MaterialRole.OWNER)
    # seed parts like the dev seed does (142 + 178 + 96 tokens)
    await parts.add_many(
        document.id,
        [
            PartDraft(
                index=0,
                title="What adaptive learning is",
                topic_ids=["topic-adaptive", "topic-chunking"],
                source_markdown="part one",
                token_count=142,
                quota_period_start=None,
                profile={},
            ),
            PartDraft(
                index=1,
                title="Topic tree and semantic chunks",
                topic_ids=["topic-chunking", "topic-tree"],
                source_markdown="part two",
                token_count=178,
                quota_period_start=None,
                profile={},
            ),
            PartDraft(
                index=2,
                title="Quota and generation pipeline",
                topic_ids=["topic-quota"],
                source_markdown="part three",
                token_count=96,
                quota_period_start=None,
                profile={},
            ),
        ],
    )
    return owner, document.id


async def test_plan_returns_preview_cost_and_available() -> None:
    service, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)

    plan, available = await service.plan(
        user_id=owner,
        document_id=document_id,
        topic_ids=["topic-adaptive", "topic-quota"],
    )

    # Small topics from different chapters share a part while it is below the
    # minimum fill threshold; generation therefore costs one unit.
    assert len(plan.parts) == 1
    assert plan.parts[0].tokens == TokenCounter().count(plan.parts[0].markdown)
    assert plan.parts[0].title == "Adaptive learning — Quota and generation pipeline"
    assert available == 20  # default monthly limit, nothing reserved

    # the plan is a pure read: the journal is untouched
    assert ledger_repo._entries == []


async def test_two_consecutive_calls_return_the_same_answer() -> None:
    service, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)

    first = await service.plan(
        user_id=owner,
        document_id=document_id,
        topic_ids=["topic-adaptive"],
    )
    second = await service.plan(
        user_id=owner,
        document_id=document_id,
        topic_ids=["topic-adaptive"],
    )
    assert first == second
    assert ledger_repo._entries == []


async def test_shared_user_cannot_plan() -> None:
    service, documents, materials, parts, _ledger, users = _service()
    _owner, document_id = await _parsed_document(users, documents, materials, parts)
    stranger = uuid4()
    await materials.create(user_id=stranger, document_id=document_id, role=MaterialRole.SHARED)

    with pytest.raises(DocumentNotFoundError):
        await service.plan(user_id=stranger, document_id=document_id, topic_ids=["topic-adaptive"])


async def test_parsing_document_is_409() -> None:
    service, documents, materials, _parts, _ledger, _users = _service()
    owner = uuid4()
    document = await documents.create(
        owner_id=owner,
        title="t",
        source_type=SourceType.UPLOAD,
        object_key="docs/x.md",
        mime_type="text/markdown",
        size_bytes=1,
        checksum="d" * 64,
    )
    await documents.set_status(document.id, DocumentStatus.PARSING)
    await materials.create(user_id=owner, document_id=document.id, role=MaterialRole.OWNER)

    with pytest.raises(DocumentNotReadyError) as exc_info:
        await service.plan(user_id=owner, document_id=document.id, topic_ids=["a"])
    assert exc_info.value.extra == {"status": "parsing"}


async def test_start_reserves_and_dispatches_after_commit() -> None:
    _, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    session = FakeSession()

    class CommitCheckingDispatcher(FakeTaskDispatcher):
        async def enqueue_part(self, part_id: UUID, *, high: bool = False) -> None:
            # the task is dispatched only after the transaction committed
            assert session.committed == 1
            await super().enqueue_part(part_id, high=high)

    dispatcher = CommitCheckingDispatcher()
    service = GenerationService(
        session_factory=_factory(session),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), SplitLimits(15_000, 22_000)),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=dispatcher,
        settings=ProcessingSettings(max_active_documents=2),
        notification_claims=FakeNotificationClaims(),
        progress_notifier=FakeProgressNotifier(),
    )
    started = await service.start(
        GenerationCommand(
            user_id=owner,
            document_id=document_id,
            topic_ids=("topic-adaptive",),
            answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
        )
    )
    assert session.committed == 1
    assert started.cost == 1
    assert started.available == 19
    assert dispatcher.calls == [("enqueue_part", (started.part_ids[0], True))]
    assert ledger_repo._entries[0].delta == -1
    part = await parts.get(started.part_ids[0])
    assert part is not None
    assert part.index == 3
    assert part.source_markdown == "a" * 1200
    assert (await users.get(owner)).profile["last_answers"]["goal"] == "exam"  # type: ignore[union-attr]


async def test_generate_fresh_parsed_document_without_existing_parts() -> None:
    service, documents, materials, parts, _ledger, users = _service()
    owner = await users.create(email="fresh@example.com", password_hash="hash")
    document = await documents.create(
        owner_id=owner.id,
        title="Fresh",
        source_type=SourceType.UPLOAD,
        object_key="source.md",
        mime_type="text/markdown",
        size_bytes=1,
        checksum="a" * 64,
    )
    await documents.set_status(document.id, DocumentStatus.PARSED)
    await documents.set_topic_tree(document.id, _TREE)
    await materials.create(user_id=owner.id, document_id=document.id, role=MaterialRole.OWNER)
    preview, _ = await service.plan(
        user_id=owner.id, document_id=document.id, topic_ids=["topic-adaptive", "topic-chunking"]
    )
    started = await service.start(
        GenerationCommand(
            user_id=owner.id,
            document_id=document.id,
            topic_ids=("topic-adaptive", "topic-chunking"),
            answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
        )
    )
    assert started.cost == len(preview.parts) == 1
    part = await parts.get(started.part_ids[0])
    assert part is not None
    assert (part.title, part.token_count) == (preview.parts[0].title, preview.parts[0].tokens)
    assert part.source_markdown == preview.parts[0].markdown == "a" * 1200
    assert part.source_ranges == preview.parts[0].source_ranges == (PartSourceRange(0, 0, 1200),)


@pytest.mark.parametrize("anchor", [None, date(2000, 1, 31)])
async def test_start_assigns_reservation_period_to_every_part(anchor: date | None) -> None:
    service, documents, materials, parts, ledger_repo, users = _service(SplitLimits(250, 500))
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    users._users[owner] = replace(users._users[owner], period_anchor=anchor)
    state = await _ledger(users, ledger_repo).available(cast(AsyncSession, FakeSession()), user_id=owner)
    started = await service.start(
        GenerationCommand(
            user_id=owner,
            document_id=document_id,
            topic_ids=("topic-adaptive", "topic-quota"),
            answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
        )
    )
    assert started.cost == len(started.part_ids) == 2
    assert all(parts.drafts[part_id].quota_period_start == state.period.start for part_id in started.part_ids)
    assert ledger_repo.entries[0].period_start == state.period.start


async def test_start_rejects_empty_source_before_reserving(monkeypatch: pytest.MonkeyPatch) -> None:
    async def empty_markdown(self: _ParsedStorage, *, bucket: StorageBucket, key: str) -> bytes:
        return b" " * 1800

    monkeypatch.setattr(_ParsedStorage, "get_object", empty_markdown)
    service, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    with pytest.raises(DocumentNotReadyError):
        await service.start(
            GenerationCommand(
                user_id=owner,
                document_id=document_id,
                topic_ids=("topic-adaptive",),
                answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
            )
        )
    assert not ledger_repo.entries
    assert len(await parts.list_by_document(document_id)) == 3


async def test_queue_failure_keeps_committed_parts_and_reservation() -> None:
    _, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    session = FakeSession()
    service = GenerationService(
        session_factory=_factory(session),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), SplitLimits(15_000, 22_000)),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=FakeTaskDispatcher(fail_with=TaskDispatchError()),
        settings=ProcessingSettings(max_active_documents=2),
        notification_claims=FakeNotificationClaims(),
        progress_notifier=FakeProgressNotifier(),
    )
    with pytest.raises(TaskDispatchError):
        await service.start(
            GenerationCommand(
                user_id=owner,
                document_id=document_id,
                topic_ids=("topic-adaptive",),
                answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
            )
        )
    assert session.committed == 1
    assert len(await parts.list_by_document(document_id)) == 4
    assert ledger_repo._entries[0].delta == -1


async def test_start_rejects_insufficient_quota_without_writes() -> None:
    _, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    users._users[owner] = replace(users._users[owner], monthly_limit=0)
    session = FakeSession()
    dispatcher = FakeTaskDispatcher()
    service = GenerationService(
        session_factory=_factory(session),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), SplitLimits(15_000, 22_000)),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=dispatcher,
        settings=ProcessingSettings(max_active_documents=2),
        notification_claims=FakeNotificationClaims(),
        progress_notifier=FakeProgressNotifier(),
    )
    with pytest.raises(QuotaExceededError) as error:
        await service.start(
            GenerationCommand(
                user_id=owner,
                document_id=document_id,
                topic_ids=("topic-adaptive",),
                answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
            )
        )
    assert error.value.extra == {"available": 0, "requested": 1}
    assert len(await parts.list_by_document(document_id)) == 3
    assert ledger_repo._entries == []
    assert dispatcher.calls == []
    assert session.rolled_back == 1
    assert session.committed == 0


async def test_start_requires_owner_even_when_processing_limit_is_full() -> None:
    _, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    stranger = await users.create(email="stranger@example.com", password_hash="hash")
    await materials.create(user_id=stranger.id, document_id=document_id, role=MaterialRole.SHARED)
    for _ in range(2):
        await documents.create(
            owner_id=stranger.id,
            title="busy",
            source_type=SourceType.UPLOAD,
            object_key="file",
            mime_type="text/markdown",
            size_bytes=1,
            checksum="a" * 64,
        )
    session = FakeSession()
    service = GenerationService(
        session_factory=_factory(session),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), SplitLimits(15_000, 22_000)),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=FakeTaskDispatcher(),
        settings=ProcessingSettings(max_active_documents=2),
        notification_claims=FakeNotificationClaims(),
        progress_notifier=FakeProgressNotifier(),
    )
    with pytest.raises(DocumentNotFoundError):
        await service.start(
            GenerationCommand(
                user_id=stranger.id,
                document_id=document_id,
                topic_ids=("topic-adaptive",),
                answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
            )
        )
    assert (await documents.get(document_id)).owner_id == owner  # type: ignore[union-attr]
    assert ledger_repo._entries == []


async def test_two_generations_send_two_emails_but_duplicate_completion_sends_one_each() -> None:
    _unused, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    claims = FakeNotificationClaims()
    sender = FakeEmailSender()
    progress_notifier = FakeProgressNotifier()
    service = GenerationService(
        session_factory=_factory(FakeSession()),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), SplitLimits(15_000, 22_000)),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=FakeTaskDispatcher(),
        settings=ProcessingSettings(),
        notification_claims=claims,
        progress_notifier=progress_notifier,
    )
    mail = NotificationService(
        session_factory=_factory(FakeSession()),
        users=lambda _: users,
        documents=lambda _: documents,
        parts=lambda _: parts,
        claims=claims,
        sender=sender,
        app_settings=AppSettings(),
        smtp_settings=SMTPSettings(enabled=True, host="localhost"),
    )
    command = GenerationCommand(
        user_id=owner,
        document_id=document_id,
        topic_ids=("topic-adaptive",),
        answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
    )
    for iteration in range(2):
        started = await service.start(command)
        for part_id in started.part_ids:
            await parts.transition(part_id, frozenset({PartStatus.QUEUED}), PartStatus.PUBLISHED)
        await documents.set_status(document_id, DocumentStatus.DONE)
        await mail.on_document_finished(document_id)
        await mail.on_document_finished(document_id)
        assert len(sender.sent) == iteration + 1
    assert claims.reset_calls == [document_id, document_id]
    assert progress_notifier.reset_calls == [document_id, document_id]


async def test_notification_reset_outage_does_not_prevent_dispatch(caplog: pytest.LogCaptureFixture) -> None:
    _unused, documents, materials, parts, ledger_repo, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    claims = FakeNotificationClaims()
    claims.fail_reset = True
    dispatcher = FakeTaskDispatcher()
    service = GenerationService(
        session_factory=_factory(FakeSession()),
        documents=lambda _: documents,
        materials=lambda _: materials,
        parts=lambda _: parts,
        users=lambda _: users,
        planner=DocumentPartPlanner(TokenCounter(), SplitLimits(15_000, 22_000)),
        storage=_ParsedStorage(),
        ledger=_ledger(users, ledger_repo),
        dispatcher=dispatcher,
        settings=ProcessingSettings(),
        notification_claims=claims,
        progress_notifier=FakeProgressNotifier(),
    )
    result = await service.start(
        GenerationCommand(
            user_id=owner,
            document_id=document_id,
            topic_ids=("topic-adaptive",),
            answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
        )
    )
    assert dispatcher.calls == [("enqueue_part", (result.part_ids[0], True))]
    assert "notification.reset_failed" in caplog.text


async def test_failed_generation_can_be_retried_from_parsed_topics() -> None:
    service, documents, materials, parts, _ledger, users = _service()
    owner, document_id = await _parsed_document(users, documents, materials, parts)
    await documents.set_status(document_id, DocumentStatus.FAILED)
    preview, _ = await service.plan(user_id=owner, document_id=document_id, topic_ids=["topic-adaptive"])
    started = await service.start(
        GenerationCommand(
            user_id=owner,
            document_id=document_id,
            topic_ids=("topic-adaptive",),
            answers=GenerationAnswers(level="novice", goal="exam", depth="standard"),
        )
    )
    assert started.cost == len(preview.parts) == 1
    saved = await documents.get(document_id)
    assert saved is not None and saved.status is DocumentStatus.GENERATING
