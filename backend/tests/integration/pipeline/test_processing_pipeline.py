"""Integration test of the story 2.7.1 pipeline against PostgreSQL."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import JsonValue
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.statuses import DocumentErrorCode, DocumentStatus, PartStatus, SourceType
from src.app.contracts.pipeline.outcomes import QuizOutcome
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.contracts.progress.event import MessageParams
from src.app.contracts.progress.stream import stream_key
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus, WidgetKind
from src.app.core.clock import SystemClock
from src.app.core.settings.pipeline import PipelineSettings
from src.app.core.settings.progress import get_progress_settings
from src.app.exceptions.tasks import TaskDispatchError
from src.app.interfaces.services.generation_progress import GenerationProgressNotifier
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.widget_usage import WidgetUsage
from src.app.observability.progress_notifier import RedisProgressNotifier
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.generation_progress_repository import GenerationProgressRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.quota.period import current_period
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.pipeline.context_loader import PartContextLoader
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.part_recovery import PartRecovery
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.app.services.solver.pipeline.watchdog import Watchdog
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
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
    *,
    part_count: int = 1,
) -> tuple[UUID, UUID, list[UUID]]:
    """Create a user, a generating document and queued parts with a reader profile."""
    async with session_factory() as session, session.begin():
        user = await UserRepository(session).create(email="pipeline@grasp.test", password_hash="hash", monthly_limit=20)
        documents = DocumentRepository(session)
        document = await documents.create(
            owner_id=user.id,
            title="Pipeline document",
            source_type=SourceType.UPLOAD,
            object_key="docs/pipeline.md",
            mime_type="text/markdown",
            size_bytes=10,
            checksum="d" * 64,
        )
        await documents.set_status(document.id, DocumentStatus.GENERATING)
        parts = await DocumentPartRepository(session).add_many(
            document.id,
            [
                PartDraft(
                    index=index,
                    title="Part",
                    topic_ids=[],
                    source_markdown="# part",
                    token_count=1,
                    quota_period_start=current_period(SystemClock().today(), None).start,
                    profile=PROFILE,
                )
                for index in range(part_count)
            ],
        )
    return user.id, document.id, [part.id for part in parts]


def _pipeline(
    session_factory: async_sessionmaker[AsyncSession],
    ledger: QuotaLedger,
    *,
    notifier: GenerationProgressNotifier,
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
        outbox=GenerationProgressRepository,
        documents_factory=DocumentRepository,
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        ledger=ledger,
    )
    return ProcessingPipeline(
        outbox=GenerationProgressRepository,
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        notifier=notifier,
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
    user_id, document_id, (part_id,) = await _chain(session_factory)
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


async def _terminal_events(
    container: ApplicationContainer, document_id: UUID, generation_index: int | None = None
) -> list[tuple[str, str | None, str | None]]:
    events = [
        json.loads(fields[b"data"])
        for _, fields in await container.progress_redis.xrange(stream_key(document_id, generation_index))
    ]
    return [
        (event["type"], event.get("part_id"), event.get("stage"))
        for event in events
        if event["type"] in {"part_ready", "document_done"}
        or (event["type"] == "error" and event.get("stage") == "failed")
    ]


async def test_concurrent_completions_wait_for_the_first_part_ready(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    user_id, document_id, (first_id, second_id) = await _chain(session_factory, part_count=2)
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_generation_start(document_id, 0)
    first_paused = asyncio.Event()
    release_first = asyncio.Event()
    second_assembling = asyncio.Event()

    class PausingNotifier(RedisProgressNotifier):
        async def emit(
            self,
            document_id: UUID,
            event_type: ProgressEventType,
            *,
            part_id: UUID | None = None,
            stage: str | None = None,
            message_key: str = "",
            message_params: MessageParams | None = None,
            error_code: DocumentErrorCode | None = None,
            key_terms: tuple[str, ...] | None = None,
            generation_index: int | None = None,
        ) -> str | None:
            result = await super().emit(
                document_id,
                event_type,
                part_id=part_id,
                stage=stage,
                message_key=message_key,
                message_params=message_params,
                error_code=error_code,
                key_terms=key_terms,
                generation_index=generation_index,
            )
            if part_id == second_id and stage == PartStatus.ASSEMBLING.value:
                second_assembling.set()
            return result

        async def publish_once(self, event: ProgressEvent, event_id: UUID) -> str | None:
            if event.part_id == first_id:
                first_paused.set()
                await release_first.wait()
            if event.event_type is ProgressEventType.DOCUMENT_DONE:
                async with session_factory() as session:
                    document = await DocumentRepository(session).get(document_id)
                    assert document is not None and document.status is DocumentStatus.DONE
            return await super().publish_once(event, event_id)

    notifier = PausingNotifier(container.progress_redis, get_progress_settings())
    pipeline = _pipeline(
        session_factory, ledger, notifier=notifier, dispatcher=FakeTaskDispatcher(), widget_id=widget_id
    )
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=2)

    async with asyncio.timeout(10), asyncio.TaskGroup() as tasks:
        tasks.create_task(pipeline.process(first_id))
        await first_paused.wait()
        tasks.create_task(pipeline.process(second_id))
        await second_assembling.wait()
        assert await _terminal_events(container, document_id, 0) == []
        release_first.set()

    assert await container.progress_redis.xlen(stream_key(document_id)) == 0
    assert await _terminal_events(container, document_id, 0) == [
        ("part_ready", str(first_id), "published"),
        ("part_ready", str(second_id), "published"),
        ("document_done", None, "done"),
    ]


@pytest.mark.parametrize("mixed", [False, True], ids=["published", "published_and_failed"])
async def test_watchdog_delivers_committed_progress_after_worker_interruption(
    session_factory: async_sessionmaker[AsyncSession], container: ApplicationContainer, mixed: bool
) -> None:
    user_id, document_id, part_ids = await _chain(session_factory, part_count=2 if mixed else 1)
    first_id = part_ids[0]
    ledger = container.quota_ledger
    dispatcher = FakeTaskDispatcher()
    notifications = FakeDocumentNotifications()

    class InterruptedNotifier(RedisProgressNotifier):
        async def publish_once(self, event: ProgressEvent, event_id: UUID) -> str | None:
            if not mixed:
                # The stream write succeeded but the relay's PostgreSQL transaction rolls back.
                await super().publish_once(event, event_id)
            raise asyncio.CancelledError

    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=InterruptedNotifier(container.progress_redis, get_progress_settings()),
        dispatcher=dispatcher,
        widget_id=await _widget(session_factory),
    )
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=len(part_ids))

    with pytest.raises(asyncio.CancelledError):
        await pipeline.process(first_id)
    async with session_factory() as session:
        parts = DocumentPartRepository(session)
        first = await parts.get(first_id)
        document = await DocumentRepository(session).get(document_id)
        assert first is not None and first.status is PartStatus.PUBLISHED
        assert document is not None and document.status is (DocumentStatus.GENERATING if mixed else DocumentStatus.DONE)

    expected: list[tuple[str, str | None, str | None]] = [("part_ready", str(first_id), "published")]
    if mixed:
        assert await _terminal_events(container, document_id) == []
        second_id = part_ids[1]
        async with session_factory() as session, session.begin():
            await session.execute(
                update(DocumentPart)
                .where(DocumentPart.id == second_id)
                .values(
                    status=PartStatus.MAIN_PASS.value,
                    attempts=2,
                    stage_changed_at=datetime.now(UTC) - timedelta(minutes=11),
                )
            )
        expected.append(("error", str(second_id), "failed"))
    else:
        assert await _terminal_events(container, document_id) == expected
    expected.append(("document_done", None, "done"))

    recovery = PartRecovery(
        outbox=GenerationProgressRepository,
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        ledger=ledger,
        dispatcher=dispatcher,
        notifier=container.progress_notifier,
        notifications=notifications,
    )
    watchdog = Watchdog(
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        recovery=recovery,
        dispatcher=dispatcher,
        metrics=RecordingMetricsCollector(),
    )
    report = await watchdog.tick()
    assert report.failed == int(mixed)
    assert (await watchdog.tick()).failed == 0
    await pipeline.process(first_id)  # A later redelivery cannot generate, charge, or emit again.

    assert await _terminal_events(container, document_id) == expected
    assert notifications.completed == [document_id]
    assert dispatcher.calls == []
    async with session_factory() as session:
        document = await DocumentRepository(session).get(document_id)
        assert document is not None and document.status is DocumentStatus.DONE
        charges = await session.scalars(
            select(GenerationLedger.op).where(GenerationLedger.document_id == document_id).order_by(GenerationLedger.id)
        )
        assert list(charges) == ["reserve", "charge"] + (["refund"] if mixed else [])


async def test_widget_usage_upsert_keeps_one_row_per_directive(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, _, (part_id,) = await _chain(session_factory)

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
    user_id, document_id, (part_id,) = await _chain(session_factory)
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


async def test_watchdog_recovers_a_failed_initial_finish_dispatch(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    user_id, document_id, (part_id,) = await _chain(session_factory)
    ledger = container.quota_ledger
    dispatcher = FakeTaskDispatcher(fail_with=TaskDispatchError())
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=FakeProgressNotifier(),
        dispatcher=dispatcher,
        widget_delays={"w1": 5.0},
        deadline_seconds=1,
    )
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)
    assert "part.enqueue_pending_widgets_failed" in caplog.text
    # A redelivery of the original task is a no-op for a published part.
    await pipeline.process(part_id)

    watchdog = Watchdog(
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        recovery=container.part_recovery,
        dispatcher=dispatcher,
        metrics=RecordingMetricsCollector(),
    )
    assert (await watchdog.tick()).lost == 0
    aged = datetime.now(UTC) - timedelta(minutes=31)
    async with session_factory() as session, session.begin():
        await session.execute(update(DocumentPart).where(DocumentPart.id == part_id).values(stage_changed_at=aged))

    # An unsuccessful recovery dispatch keeps the slot pending and backs off.
    assert (await watchdog.tick()).lost == 1
    assert "watchdog.enqueue_pending_widgets_failed" in caplog.text
    assert (await watchdog.tick()).lost == 0
    async with session_factory() as session, session.begin():
        await session.execute(
            update(DocumentPart).where(DocumentPart.id == part_id).values(pending_widgets_checked_at=aged)
        )

    dispatcher.fail_with = None
    reports = await asyncio.gather(watchdog.tick(), watchdog.tick())
    assert sum(report.lost for report in reports) == 1
    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]
    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.status == PartStatus.PUBLISHED.value
        assert part.stage_changed_at == aged and part.attempts == 1
        usages = await WidgetUsageRepository(session).list_pending(part_id)
        assert [usage.directive_ref for usage in usages] == ["w1"]
        entries = await session.scalars(select(GenerationLedger.op).where(GenerationLedger.document_id == document_id))
        assert sorted(entries) == [LedgerOp.CHARGE.value, LedgerOp.RESERVE.value]
