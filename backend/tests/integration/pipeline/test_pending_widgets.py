"""Integration test of the pending-widget finisher (story 2.7.4)."""

import hashlib
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.statuses import PartStatus, SourceType
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus, WidgetKind
from src.app.core.clock import SystemClock
from src.app.core.settings.pipeline import PipelineSettings
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.quota.period import current_period
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.pipeline.context_loader import PartContextLoader
from src.app.services.solver.pipeline.pending_widgets import PendingWidgetFinisher
from src.app.services.solver.pipeline.publisher import PartPublisher
from src.app.services.solver.pipeline.widget_usages import write_usage
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fixtures.pipeline import FakeWidgetResolver, pending_widget, ready_widget, widget_directive

pytestmark = pytest.mark.integration

PROFILE = {"level": "intermediate", "goal": "understand", "depth": "standard"}


async def _chain(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[UUID, UUID, UUID]:
    """Create a user, a document and one queued part with a reader profile."""
    async with session_factory() as session, session.begin():
        user = await UserRepository(session).create(email="pending@grasp.test", password_hash="hash", monthly_limit=20)
        document = await DocumentRepository(session).create(
            owner_id=user.id,
            title="Pending document",
            source_type=SourceType.UPLOAD,
            object_key="docs/pending.md",
            mime_type="text/markdown",
            size_bytes=10,
            checksum="e" * 64,
        )
        (part,) = await DocumentPartRepository(session).add_many(
            document.id,
            [
                PartDraft(
                    index=0,
                    title="Part",
                    topic_ids=[],
                    source_markdown="# part",
                    token_count=1,
                    quota_period_start=current_period(SystemClock().today(), None).start,
                    profile=PROFILE,
                )
            ],
        )
    return user.id, document.id, part.id


async def _widget(session_factory: async_sessionmaker[AsyncSession]) -> UUID:
    async with session_factory() as session, session.begin():
        record = await WidgetRepository(session).create(
            kind=WidgetKind.CODE,
            source_tsx="export default () => null;",
            compiled_js="export default () => null;",
        )
    return record.id


async def _publish_with_pending(
    session_factory: async_sessionmaker[AsyncSession],
    ledger: QuotaLedger,
    part_id: UUID,
) -> None:
    """Move the part to published with one pending widget slot."""
    context_loader = PartContextLoader(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        documents_factory=DocumentRepository,
        images_factory=ImageRepository,
        users_factory=UserRepository,
    )
    publisher = PartPublisher(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        ledger=ledger,
    )
    async with session_factory() as session, session.begin():
        await DocumentPartRepository(session).transition(
            part_id,
            frozenset({PartStatus.QUEUED}),
            PartStatus.ASSEMBLING,
        )
    context = await context_loader.load(part_id)
    from src.app.contracts.pipeline.page_content import PageContent

    content = PageContent(
        title="Part",
        markdown="# part",
        widgets={
            "w2": {
                "status": "pending",
                "title": "Виджет не готов",
                "fallback": {"type": "text", "text": "Виджет не готов"},
            }
        },
    )
    await publisher.publish(
        context,
        content,
        {"w2": pending_widget(widget_directive("w2"))},
        {"w2": 1},
    )


def _finisher(
    session_factory: async_sessionmaker[AsyncSession],
    resolver: FakeWidgetResolver,
    notifier: FakeProgressNotifier,
    *,
    deadline_seconds: int = 255,
) -> PendingWidgetFinisher:
    return PendingWidgetFinisher(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        context_loader=PartContextLoader(
            session_factory=session_factory,
            parts_factory=DocumentPartRepository,
            documents_factory=DocumentRepository,
            images_factory=ImageRepository,
            users_factory=UserRepository,
        ),
        widget_resolver=resolver,
        notifier=notifier,
        settings=PipelineSettings(
            widget_deadline_seconds=deadline_seconds,
            max_concurrency=4,
            pending_retry_limit=2,
        ),
    )


async def test_pending_widget_is_finished_without_new_quota_entries(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id = await _widget(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=widget_id)})
    notifier = FakeProgressNotifier()
    finisher = _finisher(session_factory, resolver, notifier)

    result = await finisher.finish(part_id)

    assert result.ready == 1
    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.content is not None
        widgets = part.content["widgets"]
        assert isinstance(widgets, dict)
        slot = widgets["w2"]
        assert isinstance(slot, dict)
        assert slot["status"] == "ready"

        rows = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert len(rows) == 1
        assert rows[0].status == UsageStatus.READY.value
        assert rows[0].widget_id == widget_id

        entries = (await session.scalars(select(GenerationLedger).where(GenerationLedger.part_id == part_id))).all()
        assert [entry.op for entry in entries] == [LedgerOp.CHARGE.value]

    assert [(event[1].value, event[3]) for event in notifier.events] == [("stage", "resolving")]


async def test_second_finish_run_changes_nothing(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id = await _widget(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=widget_id)})
    finisher = _finisher(session_factory, resolver, FakeProgressNotifier())

    await finisher.finish(part_id)
    result = await finisher.finish(part_id)

    assert result.ready == 0
    assert len(resolver.requests) == 1
    async with session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(GenerationLedger).where(GenerationLedger.part_id == part_id)
        )
        assert count == 1


async def test_finish_keeps_the_quota_untouched(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    async with session_factory() as session:
        before = await session.scalar(
            select(func.count()).select_from(GenerationLedger).where(GenerationLedger.part_id == part_id)
        )

    finisher = _finisher(session_factory, FakeWidgetResolver(errors=["w2"]), FakeProgressNotifier())
    await finisher.finish(part_id)

    async with session_factory() as session:
        after = await session.scalar(
            select(func.count()).select_from(GenerationLedger).where(GenerationLedger.part_id == part_id)
        )
    assert before == after


async def test_pending_slot_survives_a_failing_retry(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    resolver = FakeWidgetResolver(delays={"w2": 5.0})
    finisher = _finisher(session_factory, resolver, FakeProgressNotifier(), deadline_seconds=1)

    result = await finisher.finish(part_id)

    assert result.pending == 1
    async with session_factory() as session:
        rows = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert rows[0].status == UsageStatus.PENDING.value
        assert rows[0].params is not None
        assert rows[0].params["attempts"] == 1


async def test_usage_stores_the_serialized_directive_for_the_retry(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    async with session_factory() as session, session.begin():
        await WidgetUsageRepository(session).upsert(
            part_id=part_id,
            directive_ref="w2",
            widget_id=None,
            params={"directive": {"ref": "w2", "kind": "widget", "intent": "Схема", "source_span": "SYN"}},
            position=1,
            status=UsageStatus.PENDING,
        )

    resolver = FakeWidgetResolver()
    finisher = _finisher(session_factory, resolver, FakeProgressNotifier())
    await finisher.finish(part_id)

    assert resolver.requests[0].directive.ref == "w2"
    assert resolver.requests[0].directive.intent == "Схема"


async def test_ready_usage_keeps_its_own_params(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    async with session_factory() as session, session.begin():
        await write_usage(
            WidgetUsageRepository(session),
            part_id,
            "w2",
            ready_widget(widget_directive("w2"), widget_id=await _widget(session_factory)),
            1,
        )

    async with session_factory() as session:
        rows = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert rows[0].status == UsageStatus.READY.value
        assert rows[0].params is not None
        assert rows[0].params["nodes"] == [{"id": "client"}]


async def test_quiz_key_of_the_published_part_is_unchanged(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    async with session_factory() as session, session.begin():
        part = await DocumentPartRepository(session).get(part_id)
        assert part is not None and part.content is not None
        part.content["quizzes"] = [{"key": hashlib.sha1(f"{part_id}0".encode()).hexdigest()[:12], "ref": "q1"}]
        await DocumentPartRepository(session).update_content(part_id, part.content)

    finisher = _finisher(session_factory, FakeWidgetResolver(errors=["w2"]), FakeProgressNotifier())
    await finisher.finish(part_id)

    async with session_factory() as session:
        part = await DocumentPartRepository(session).get(part_id)
        assert part is not None and part.content is not None
        quizzes = part.content["quizzes"]
        assert isinstance(quizzes, list)
        first = quizzes[0]
        assert isinstance(first, dict)
        assert first["key"] == hashlib.sha1(f"{part_id}0".encode()).hexdigest()[:12]
