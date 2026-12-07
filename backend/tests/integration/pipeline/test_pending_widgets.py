"""Integration test of the pending-widget finisher (story 2.7.4)."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from pydantic import JsonValue
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from evals.decision_events import PartSummaryEvent
from evals.metrics import summarize_parts
from evals.part_eval import finish_pending
from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.statuses import PartStatus, SourceType
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus, WidgetKind
from src.app.core.clock import SystemClock
from src.app.core.settings.pipeline import PipelineSettings
from src.app.exceptions.tasks import TaskDispatchError
from src.app.interfaces.services.pipeline_stages import PartContextLoaderPort
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.widget_usage import WidgetUsage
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
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.pending_widgets import PendingWidgetFinisher
from src.app.services.solver.pipeline.watchdog import Watchdog
from src.app.services.solver.pipeline.widget_usages import write_usage
from src.app.tasks import parts
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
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
    context_loader = _context_loader(session_factory)
    publisher = PartPublisher(
        outbox=GenerationProgressRepository,
        documents_factory=DocumentRepository,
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
    context_loader: PartContextLoaderPort | None = None,
) -> PendingWidgetFinisher:
    return PendingWidgetFinisher(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        context_loader=context_loader if context_loader is not None else _context_loader(session_factory),
        widget_resolver=resolver,
        notifier=notifier,
        settings=PipelineSettings(
            widget_deadline_seconds=deadline_seconds,
            max_concurrency=4,
            pending_retry_limit=2,
        ),
    )


def _context_loader(session_factory: async_sessionmaker[AsyncSession]) -> PartContextLoader:
    return PartContextLoader(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        documents_factory=DocumentRepository,
        images_factory=ImageRepository,
        users_factory=UserRepository,
    )


def _run_tasks_on_test_loop(monkeypatch: pytest.MonkeyPatch, container: ApplicationContainer) -> None:
    loop = asyncio.get_running_loop()

    def runner[T](fn: Callable[[ApplicationContainer], Awaitable[T]], **log_context: str) -> T:
        async def run() -> T:
            return await fn(container)

        return asyncio.run_coroutine_threadsafe(run(), loop).result()

    monkeypatch.setattr(parts, "run_async", runner)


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
    monkeypatch: pytest.MonkeyPatch,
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
    assert (await finisher.finish(part_id)).ready == 1
    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        before = (part.content, part.pending_widgets_checked_at)

    dispatcher = FakeTaskDispatcher()
    monkeypatch.setitem(container.__dict__, "pending_widget_finisher", finisher)
    monkeypatch.setitem(container.__dict__, "task_dispatcher", dispatcher)
    _run_tasks_on_test_loop(monkeypatch, container)
    await asyncio.to_thread(parts.finish_pending_widgets.run, str(part_id))

    assert len(resolver.requests) == 1
    assert len(notifier.events) == 1
    assert dispatcher.calls == []
    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert (part.content, part.pending_widgets_checked_at) == before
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


@pytest.mark.parametrize("status", [UsageStatus.READY, UsageStatus.FALLBACK])
async def test_eval_reports_the_saved_outcome_of_a_pending_slot(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    monkeypatch: pytest.MonkeyPatch,
    status: UsageStatus,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)
    if status is UsageStatus.READY:
        widget_id = await _widget(session_factory)
        resolver = FakeWidgetResolver({"w2": ready_widget(widget_directive("w2"), widget_id=widget_id)})
    else:
        resolver = FakeWidgetResolver(delays={"w2": 5.0})
    finisher = _finisher(session_factory, resolver, FakeProgressNotifier(), deadline_seconds=1)
    monkeypatch.setattr(container, "pending_widget_finisher", finisher)

    deferred = await finish_pending(container, part_id)

    assert deferred is not None
    async with session_factory() as session:
        saved = await session.scalar(select(WidgetUsage.status).where(WidgetUsage.part_id == part_id))
    assert saved == status.value
    summary = PartSummaryEvent(
        event="part.summary", part_id=str(part_id), duration_s=1, stage_durations={}, usage_by_model={}
    )
    report = summarize_parts([summary], {}, {str(part_id): deferred})
    assert report["pending_widgets"] == {
        "initially_pending": 1,
        "finalized": 1,
        "ready": int(saved == UsageStatus.READY.value),
        "fallback": int(saved == UsageStatus.FALLBACK.value),
        "remaining": 0,
    }


class _ConcurrentContextLoader:
    def __init__(self, loader: PartContextLoader) -> None:
        self._loader = loader
        self._barrier = asyncio.Barrier(2)

    async def load(self, part_id: UUID) -> PartContext:
        context = await self._loader.load(part_id)
        # Both workers must have taken the same snapshot before they can resolve.
        async with asyncio.timeout(5):
            await self._barrier.wait()
        return context


async def test_concurrent_timeouts_increment_and_requeue_once(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    resolver = FakeWidgetResolver(delays={"w2": 5.0})
    finisher = _finisher(
        session_factory,
        resolver,
        FakeProgressNotifier(),
        deadline_seconds=1,
        context_loader=_ConcurrentContextLoader(_context_loader(session_factory)),
    )
    dispatcher = FakeTaskDispatcher()
    monkeypatch.setitem(container.__dict__, "pending_widget_finisher", finisher)
    monkeypatch.setitem(container.__dict__, "task_dispatcher", dispatcher)
    _run_tasks_on_test_loop(monkeypatch, container)

    await asyncio.gather(
        asyncio.to_thread(parts.finish_pending_widgets.run, str(part_id)),
        asyncio.to_thread(parts.finish_pending_widgets.run, str(part_id)),
    )

    assert len(resolver.requests) == 2
    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]
    async with session_factory() as session:
        (usage,) = await WidgetUsageRepository(session).list_pending(part_id)
        assert usage.params is not None and usage.params["attempts"] == 1
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.content is not None
        assert part.content["widgets"]["w2"]["status"] == "pending"


class _InterruptedContextLoader:
    async def load(self, part_id: UUID) -> PartContext:
        raise SoftTimeLimitExceeded()


@pytest.mark.parametrize("interrupted", [False, True], ids=["repeat-dispatch-failure", "soft-time-limit"])
async def test_watchdog_recovers_a_finish_task_that_leaves_the_widget_pending(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    interrupted: bool,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id = await _widget(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    dispatcher = FakeTaskDispatcher(fail_with=TaskDispatchError())
    notifier = FakeProgressNotifier()
    directive = widget_directive("w2")
    finisher = _finisher(
        session_factory,
        FakeWidgetResolver({"w2": pending_widget(directive)}),
        notifier,
        context_loader=_InterruptedContextLoader() if interrupted else None,
    )
    monkeypatch.setitem(container.__dict__, "pending_widget_finisher", finisher)
    monkeypatch.setitem(container.__dict__, "task_dispatcher", dispatcher)
    _run_tasks_on_test_loop(monkeypatch, container)
    await asyncio.to_thread(parts.finish_pending_widgets.run, str(part_id))
    assert ("part.pending_widgets_soft_limit" if interrupted else "part.enqueue_pending_widgets_failed") in caplog.text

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
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.pending_widgets_checked_at is not None
        assert (await WidgetUsageRepository(session).list_pending(part_id))[0].status is UsageStatus.PENDING
        part.pending_widgets_checked_at = aged

    dispatcher.fail_with = None
    assert (await watchdog.tick()).lost == 1
    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]
    ready = _finisher(
        session_factory, FakeWidgetResolver({"w2": ready_widget(directive, widget_id=widget_id)}), notifier
    )
    monkeypatch.setitem(container.__dict__, "pending_widget_finisher", ready)
    await asyncio.to_thread(parts.finish_pending_widgets.run, str(part_id))

    async with session_factory() as session, session.begin():
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.status == PartStatus.PUBLISHED.value
        assert part.content is not None and part.content["widgets"]["w2"]["status"] == "ready"
        part.pending_widgets_checked_at = aged
        entries = await session.scalars(select(GenerationLedger.op).where(GenerationLedger.document_id == document_id))
        assert sorted(entries) == [LedgerOp.CHARGE.value, LedgerOp.RESERVE.value]

    assert (await watchdog.tick()).lost == 0
    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]


async def test_legacy_pending_usage_defaults_to_zero_attempts(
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

    directive = widget_directive("w2", intent="Схема", source_span="SYN")
    resolver = FakeWidgetResolver({"w2": pending_widget(directive)})
    finisher = _finisher(session_factory, resolver, FakeProgressNotifier())
    result = await finisher.finish(part_id)

    assert result.pending == 1
    (request,) = resolver.requests
    assert request.directive == directive
    async with session_factory() as session:
        (usage,) = await WidgetUsageRepository(session).list_pending(part_id)
        assert usage.params is not None and usage.params["attempts"] == 1


@pytest.mark.parametrize(
    ("directive_updates", "attempts"),
    [
        ({"ref": "w1"}, 0),
        ({"kind": ["widget"]}, 0),
        ({"intent": 123}, 0),
        ({"source_span": None}, 0),
        ({"primitive_hint": {}}, 0),
        ({"mode_hint": "unknown"}, 0),
        ({"params_hint": []}, 0),
        ({}, True),
        ({}, -1),
        ({}, 1.0),
        ({}, "1"),
        ({}, None),
    ],
)
async def test_invalid_retry_params_degrade_to_text_without_resolving(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    directive_updates: dict[str, JsonValue],
    attempts: JsonValue,
) -> None:
    ledger = container.quota_ledger
    user_id, document_id, part_id = await _chain(session_factory)
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
    await _publish_with_pending(session_factory, ledger, part_id)

    directive = {"ref": "w2", "kind": "widget", "intent": "Схема", "source_span": "SYN", **directive_updates}
    async with session_factory() as session, session.begin():
        await WidgetUsageRepository(session).upsert(
            part_id=part_id,
            directive_ref="w2",
            widget_id=None,
            params={"directive": directive, "attempts": attempts},
            position=1,
            status=UsageStatus.PENDING,
        )

    resolver = FakeWidgetResolver()
    result = await _finisher(session_factory, resolver, FakeProgressNotifier()).finish(part_id)

    assert (result.ready, result.failed, result.pending) == (0, 1, 0)
    assert resolver.requests == []
    async with session_factory() as session:
        usage = await session.scalar(select(WidgetUsage).where(WidgetUsage.part_id == part_id))
        assert usage is not None and usage.status == UsageStatus.FALLBACK.value
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.content is not None
        slot = part.content["widgets"]["w2"]
        assert slot["status"] == "fallback"
        assert slot["fallback"]["type"] == "text"
        assert usage.params == slot["fallback"]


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
