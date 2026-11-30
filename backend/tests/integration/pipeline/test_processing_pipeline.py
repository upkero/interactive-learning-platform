"""Integration test of the story 2.7.1 pipeline against PostgreSQL."""

import hashlib
from uuid import UUID

import pytest
from pydantic import JsonValue
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.statuses import PartStatus, SourceType
from src.app.contracts.pipeline.outcomes import QuizOutcome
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
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.app.services.solver.pipeline.publisher import PartPublisher
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fixtures.pipeline import (
    FakeMainPass,
    FakeQuizGenerator,
    FakeWidgetResolver,
    build_main_pass_result,
    quiz_directive,
    ready_widget,
    widget_directive,
)

pytestmark = pytest.mark.integration

PROFILE = {"level": "intermediate", "goal": "understand", "depth": "standard"}

QUIZ_PUBLIC: dict[str, JsonValue] = {
    "type": "single_choice",
    "prompt": "Что такое ACK?",
    "options": [{"id": "a", "text": "Подтверждение"}],
}
QUIZ_ANSWER: dict[str, JsonValue] = {
    "correct_id": "a",
    "explanation": "ACK подтверждает сегмент.",
    "why_wrong": {},
}


async def _widget(session_factory: async_sessionmaker[AsyncSession]) -> UUID:
    """A stored widget: the usage table references it by a foreign key."""
    async with session_factory() as session, session.begin():
        record = await WidgetRepository(session).create(
            kind=WidgetKind.CODE,
            source_tsx="export default () => null;",
            compiled_js="export default () => null;",
        )
    return record.id


async def _chain(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[UUID, UUID, UUID]:
    """Create a user, a document and one queued part with a reader profile."""
    async with session_factory() as session, session.begin():
        user = await UserRepository(session).create(email="pipeline@grasp.test", password_hash="hash", monthly_limit=20)
        document = await DocumentRepository(session).create(
            owner_id=user.id,
            title="Pipeline document",
            source_type=SourceType.UPLOAD,
            object_key="docs/pipeline.md",
            mime_type="text/markdown",
            size_bytes=10,
            checksum="d" * 64,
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


def _pipeline(
    session_factory: async_sessionmaker[AsyncSession],
    ledger: QuotaLedger,
    *,
    notifier: FakeProgressNotifier,
    dispatcher: FakeTaskDispatcher,
    widget_id: UUID | None = None,
    widget_delays: dict[str, float] | None = None,
    quiz_outcomes: dict[str, QuizOutcome] | None = None,
    deadline_seconds: int = 255,
) -> ProcessingPipeline:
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
    return ProcessingPipeline(
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        ledger=ledger,
        notifier=notifier,
        users=UserRepository,
        notifications=FakeDocumentNotifications(),
        dispatcher=dispatcher,
        main_pass=FakeMainPass(build_main_pass_result([widget_directive("w1"), quiz_directive("q1")])),
        widget_resolver=FakeWidgetResolver(
            {"w1": ready_widget(widget_directive("w1"), widget_id=widget_id)},
            delays=widget_delays,
        ),
        quiz_generator=FakeQuizGenerator(quiz_outcomes or {}),
        page_assembler=PageAssembler(),
        publisher=publisher,
        context_loader=context_loader,
        settings=PipelineSettings(widget_deadline_seconds=deadline_seconds, max_concurrency=4),
    )


async def test_full_pass_publishes_the_part_with_usages_and_one_quota_charge(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    notifier = FakeProgressNotifier()
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=notifier,
        dispatcher=dispatcher,
        widget_id=widget_id,
        quiz_outcomes={"q1": QuizOutcome.ready(directive_ref="q1", public=QUIZ_PUBLIC, answer=QUIZ_ANSWER)},
    )

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)

    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert part.status == PartStatus.PUBLISHED.value
        assert part.published_at is not None
        assert part.content is not None
        expected_key = hashlib.sha1(f"{part_id}0".encode()).hexdigest()[:12]
        assert part.content["quizzes"] == [
            {"key": expected_key, "ref": "q1", **QUIZ_PUBLIC},
        ]
        assert part.content["answer_keys"] == {expected_key: QUIZ_ANSWER}

        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert [row.directive_ref for row in usages] == ["w1"]
        assert usages[0].status == UsageStatus.READY.value
        assert usages[0].position == 0
        assert usages[0].widget_id is not None

        entries = (
            await session.scalars(
                select(GenerationLedger).where(GenerationLedger.part_id == part_id).order_by(GenerationLedger.id)
            )
        ).all()
        assert [entry.op for entry in entries] == [LedgerOp.CHARGE.value]

    stages = [(event[1].value, event[3]) for event in notifier.events]
    assert ("part_status", "main_pass") in stages
    assert ("stage", "resolving") in stages
    assert ("part_status", "assembling") in stages
    assert ("part_ready", "published") in stages


async def test_repeated_publish_is_a_noop_without_a_second_charge(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    notifier = FakeProgressNotifier()
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=notifier,
        dispatcher=dispatcher,
        widget_id=widget_id,
        quiz_outcomes={},
    )

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)
    events_after_first = len(notifier.events)

    # The part is published now; a second delivery must change nothing.
    await pipeline.process(part_id)

    async with session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(GenerationLedger).where(GenerationLedger.part_id == part_id)
        )
        assert count == 1
        usages = await session.scalar(
            select(func.count()).select_from(WidgetUsage).where(WidgetUsage.part_id == part_id)
        )
        assert usages == 1

    assert len(notifier.events) == events_after_first


async def test_widget_usage_upsert_keeps_one_row_per_directive(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, _, part_id = await _chain(session_factory)

    async with session_factory() as session, session.begin():
        repository = WidgetUsageRepository(session)
        first = await repository.upsert(
            part_id=part_id,
            directive_ref="w1",
            widget_id=None,
            params={"directive": {"ref": "w1"}},
            position=0,
            status=UsageStatus.PENDING,
        )
        second = await repository.upsert(
            part_id=part_id,
            directive_ref="w1",
            widget_id=None,
            params={"directive": {"ref": "w1"}, "fallback": {"type": "text", "text": "готово"}},
            position=0,
            status=UsageStatus.READY,
        )

    assert first.id == second.id
    async with session_factory() as session:
        rows = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert len(rows) == 1
        assert rows[0].status == UsageStatus.READY.value
        assert rows[0].params == {"directive": {"ref": "w1"}, "fallback": {"type": "text", "text": "готово"}}


async def test_timed_out_widget_is_published_as_pending_and_queued_for_finish(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    notifier = FakeProgressNotifier()
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=notifier,
        dispatcher=dispatcher,
        widget_id=widget_id,
        widget_delays={"w1": 5.0},
        quiz_outcomes={},
        deadline_seconds=1,
    )

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)

    async with session_factory() as session:
        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert len(usages) == 1
        assert usages[0].status == UsageStatus.PENDING.value
        assert usages[0].params is not None
        assert usages[0].params["directive"]["ref"] == "w1"
        assert usages[0].params["fallback"]["type"] == "text"

    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]
