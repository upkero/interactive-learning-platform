"""Unit tests of the part-processing pipeline (story 2.7.1)."""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from logging import getLogger
from typing import cast
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from evals.metrics import decision_metrics
from evals.part_eval import DecisionCapture
from src.app.contracts.documents.statuses import DocumentErrorCode, PartStatus
from src.app.contracts.llm.token_usage import TokenUsage
from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.requests import WidgetResolveRequest
from src.app.contracts.progress import ProgressEventType
from src.app.contracts.progress.event import MessageParams
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.core.settings.pipeline import PipelineSettings
from src.app.exceptions.llm import LLMOutputTruncatedError, LLMRateLimitError
from src.app.interfaces.services.pipeline_stages import PageAssemblerPort, PartPublisherPort, QuizGeneratorPort
from src.app.llm.instrumented_llm_client import InstrumentedLLMClient
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.app.services.solver.quizzes.quiz_generator import QuizGenerator
from src.app.services.solver.quizzes.quiz_generator_adapter import QuizGeneratorAdapter
from src.app.services.solver.quizzes.quiz_verifier import QuizVerifier
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fakes.repositories.widgets import FakeWidgetUsageRepository
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fixtures.pipeline import (
    FakeContextLoader,
    FakeMainPass,
    FakePageAssembler,
    FakeQuizGenerator,
    FakeWidgetResolver,
    RecordingPartRepository,
    build_context,
    build_main_pass_result,
    quiz_directive,
    ready_widget,
    widget_directive,
)
from tests.support.fixtures.solver import RecoveryFixture, build_recovery

pytestmark = pytest.mark.unit


class _Harness:
    """Pipeline with in-memory repositories and the recording notifier."""

    def __init__(
        self,
        pipeline: ProcessingPipeline,
        parts: RecordingPartRepository,
        usages: FakeWidgetUsageRepository,
        notifier: FakeProgressNotifier,
        dispatcher: FakeTaskDispatcher,
        notifications: FakeDocumentNotifications,
        case: RecoveryFixture,
        metrics: RecordingMetricsCollector,
    ) -> None:
        self.pipeline = pipeline
        self.parts = parts
        self.usages = usages
        self.notifier = notifier
        self.dispatcher = dispatcher
        self.notifications = notifications
        self.case = case
        self.metrics = metrics

    @property
    def events(self) -> list[tuple[str, str | None]]:
        return [(event[1].value, event[3]) for event in self.notifier.events]

    @property
    def part_outcomes(self) -> list[str]:
        """Outcomes of the observed duration of the part."""
        return [
            histogram.labels["outcome"]
            for histogram in self.metrics.histograms_named("part.processing_duration_seconds")
        ]


async def _harness(
    case: RecoveryFixture,
    *,
    widget_outcomes: dict[str, object] | None = None,
    quiz_outcomes: dict[str, QuizOutcome] | None = None,
    widget_errors: tuple[str, ...] = (),
    quiz_errors: tuple[str, ...] = (),
    widget_delays: dict[str, float] | None = None,
    directives: Sequence[MainPassDirective] | None = None,
    widget_resolver: FakeWidgetResolver | None = None,
    quiz_generator: QuizGeneratorPort | None = None,
    notifier: FakeProgressNotifier | None = None,
    main_pass_error: BaseException | None = None,
    assembler: PageAssemblerPort | None = None,
    publisher_factory: Callable[[RecordingPartRepository], PartPublisherPort] | None = None,
    settings: PipelineSettings | None = None,
    metrics: RecordingMetricsCollector | None = None,
) -> _Harness:
    parts = RecordingPartRepository()
    parts.store_record(replace(case.part, status=PartStatus.QUEUED, attempts=0))
    parts.owners[case.part.id] = case.parts.owners[case.part.id]
    case.documents.attach_parts(parts)

    context = build_context(part_id=case.part.id, document_id=case.document.id)
    notifier = notifier or FakeProgressNotifier()
    dispatcher = FakeTaskDispatcher()
    notifications = FakeDocumentNotifications()
    usages = FakeWidgetUsageRepository()
    widgets = widget_outcomes or {}
    collector = metrics if metrics is not None else RecordingMetricsCollector()
    main_pass = FakeMainPass(
        build_main_pass_result(directives or [widget_directive("w1"), quiz_directive("q1")]),
        error=main_pass_error,
    )
    pipeline = ProcessingPipeline(
        session_factory=cast(async_sessionmaker[AsyncSession], lambda: case.session),
        parts=lambda _: parts,
        documents=lambda _: case.documents,
        outbox=lambda _: case.outbox,
        notifier=notifier,
        notifications=notifications,
        dispatcher=dispatcher,
        metrics=collector,
        main_pass=main_pass,
        widget_resolver=widget_resolver
        or FakeWidgetResolver(
            widgets,  # type: ignore[arg-type]
            errors=widget_errors,
            delays=widget_delays,
        ),
        quiz_generator=quiz_generator or FakeQuizGenerator(quiz_outcomes or {}, errors=quiz_errors),
        page_assembler=assembler or FakePageAssembler(),
        publisher=publisher_factory(parts)
        if publisher_factory is not None
        else PartPublisher(
            session_factory=cast(async_sessionmaker[AsyncSession], lambda: case.session),
            parts_factory=lambda _: parts,
            usages_factory=lambda _: usages,
            ledger=case.quota,
            documents_factory=lambda _: case.documents,
            outbox=lambda _: case.outbox,
        ),
        context_loader=FakeContextLoader(context),
        settings=settings or PipelineSettings(widget_deadline_seconds=255, max_concurrency=4),
    )
    return _Harness(pipeline, parts, usages, notifier, dispatcher, notifications, case, collector)


async def test_full_pass_moves_the_part_through_every_stage() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_outcomes={"q1": QuizOutcome.ready(directive_ref="q1", public={}, answer={})},
    )

    await harness.pipeline.process(case.part.id)

    assert [status for _, status in harness.parts.transitions] == [
        PartStatus.MAIN_PASS,
        PartStatus.RESOLVING,
        PartStatus.ASSEMBLING,
        PartStatus.PUBLISHED,
    ]
    part = await harness.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.PUBLISHED
    assert part.attempts == 1
    assert [entry.op.value for entry in case.ledger.entries] == ["reserve", "charge"]
    assert harness.notifications.completed == [case.document.id]
    assert harness.part_outcomes == ["published"]


async def test_progress_events_follow_the_story_order() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_outcomes={"q1": QuizOutcome.ready(directive_ref="q1", public={}, answer={})},
    )

    await harness.pipeline.process(case.part.id)

    assert harness.events == [
        ("part_status", "main_pass"),
        ("stage", "resolving"),
        ("stage", "resolving"),
        ("part_status", "assembling"),
        ("part_ready", "published"),
        ("document_done", "done"),
    ]
    keys = [event[4] for event in harness.notifier.events]
    assert keys[1:3] == ["found_directives", "widget_ready"]
    assert harness.notifier.message_params[1] == {"part": "1", "widgets": 1, "quizzes": 1}
    assert harness.notifier.key_terms_list[-2] == ("SYN", "ACK")


async def test_ready_widget_is_reported_and_pending_widget_is_queued_for_finish() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_outcomes={},
        widget_delays={"w1": 3.0},
        settings=PipelineSettings(widget_deadline_seconds=1, max_concurrency=2),
    )

    await harness.pipeline.process(case.part.id)

    rows = harness.usages.rows()
    assert rows and rows[0].status.value == "pending"
    assert harness.dispatcher.calls == [("enqueue_finish_pending", (case.part.id,))]


class _WidgetProgressNotifier(FakeProgressNotifier):
    def __init__(self, *, fail_widget: bool = False) -> None:
        super().__init__()
        self.fail_widget = fail_widget
        self.widget_reported = asyncio.Event()
        self.widget_attempts = 0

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
        if event_type is ProgressEventType.STAGE and message_key == "widget_ready":
            self.widget_attempts += 1
            self.widget_reported.set()
            if self.fail_widget:
                raise RuntimeError("progress connection failed")
        return await super().emit(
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


async def test_widget_progress_is_sent_while_another_widget_is_still_resolving() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    slow = widget_directive("slow", intent="Slow widget")
    fast = widget_directive("fast", intent="Fast widget")
    release_slow = asyncio.Event()
    slow_started = asyncio.Event()

    class Resolver(FakeWidgetResolver):
        async def resolve(self, request: WidgetResolveRequest) -> WidgetOutcome:
            if request.directive.ref == slow.ref:
                slow_started.set()
                await release_slow.wait()
            return await super().resolve(request)

    notifier = _WidgetProgressNotifier()
    harness = await _harness(
        case,
        directives=[slow, fast],
        widget_resolver=Resolver({directive.ref: ready_widget(directive) for directive in (slow, fast)}),
        notifier=notifier,
    )

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(harness.pipeline.process(case.part.id))
        await asyncio.wait_for(slow_started.wait(), timeout=1)
        await asyncio.wait_for(notifier.widget_reported.wait(), timeout=1)
        assert harness.events == [
            ("part_status", "main_pass"),
            ("stage", "resolving"),
            ("stage", "resolving"),
        ]
        assert notifier.message_params[-1] == {"widget_title": fast.intent}
        release_slow.set()

    assert notifier.widget_attempts == 1
    assert {usage.status.value for usage in harness.usages.rows()} == {"ready"}
    assert harness.part_outcomes == ["published"]


async def test_widget_notification_failure_keeps_ready_widgets_and_publication(
    caplog: pytest.LogCaptureFixture,
) -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    first = widget_directive("first")
    second = widget_directive("second")
    notifier = _WidgetProgressNotifier(fail_widget=True)
    harness = await _harness(
        case,
        directives=[first, second],
        widget_outcomes={directive.ref: ready_widget(directive) for directive in (first, second)},
        notifier=notifier,
    )

    await harness.pipeline.process(case.part.id)

    usages = harness.usages.rows()
    assert len(usages) == 2
    assert all(usage.status.value == "ready" for usage in usages)
    assert notifier.widget_attempts == 1
    assert harness.part_outcomes == ["published"]
    assert "widget.ready_notification_failed" in caplog.messages


async def test_repeated_delivery_does_not_publish_twice() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_outcomes={},
    )

    await harness.pipeline.process(case.part.id)
    events_after_first = len(harness.notifier.events)
    await harness.pipeline.process(case.part.id)

    assert len(harness.notifier.events) == events_after_first
    assert [entry.op.value for entry in case.ledger.entries] == ["reserve", "charge"]
    assert len(harness.usages.rows()) == 1


async def test_main_pass_failure_leaves_the_part_for_the_watchdog() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        main_pass_error=RuntimeError("model is down"),
    )

    with pytest.raises(RuntimeError, match="model is down"):
        await harness.pipeline.process(case.part.id)

    part = await harness.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.MAIN_PASS
    assert [entry.op.value for entry in case.ledger.entries] == ["reserve"]
    assert harness.events == [("part_status", "main_pass")]


async def test_dropped_quiz_is_removed_from_the_page() -> None:
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_errors=("q1",),
        assembler=PageAssembler(),
    )

    await harness.pipeline.process(case.part.id)

    part = await harness.parts.get(case.part.id)
    assert part is not None and part.content is not None
    markdown = part.content["markdown"]
    quizzes = part.content["quizzes"]
    answer_keys = part.content["answer_keys"]
    assert isinstance(markdown, str) and "::quiz" not in markdown
    assert quizzes == []
    assert answer_keys == {}


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (LLMOutputTruncatedError(usage=TokenUsage(100, 25, 4, 2)), "truncated_model_response"),
        (LLMRateLimitError(), "provider_error"),
        (TimeoutError(), "timeout"),
    ],
)
async def test_part_publishes_and_reports_dropped_quiz(
    caplog: pytest.LogCaptureFixture, error: Exception, reason: str
) -> None:
    fake_llm = FakeLLMClient(structured=[error])
    llm = InstrumentedLLMClient(client=fake_llm, logger=getLogger("grasp.llm"))
    generator = QuizGeneratorAdapter(
        QuizGenerator(
            llm=llm,
            verifier=QuizVerifier(llm=llm),
            decision_log=DecisionLog(metrics=RecordingMetricsCollector()),
        )
    )
    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_generator=generator,
        assembler=PageAssembler(),
    )

    logger = getLogger("grasp.decisions")
    capture = DecisionCapture()
    logger.addHandler(capture)
    try:
        with caplog.at_level("INFO", logger="grasp.decisions"):
            await harness.pipeline.process(case.part.id)
    finally:
        logger.removeHandler(capture)

    part = await harness.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.PUBLISHED
    assert part.content is not None and part.content["quizzes"] == []
    outcomes = [record for record in caplog.records if getattr(record, "event", None) == "quiz.outcome"]
    assert [record.__dict__["directive_ref"] for record in outcomes] == ["q1"]
    assert decision_metrics(capture.events)["quiz"] == {
        "single_choice": {
            "directives": 1,
            "dropped": 1,
            "dropped_rate": 1.0,
            "drop_reasons": {reason: 1},
        },
    }
    if isinstance(error, LLMOutputTruncatedError):
        summary = next(record for record in caplog.records if getattr(record, "event", None) == "part.summary")
        assert summary.__dict__["usage_by_model"]["quiz_gen"][fake_llm.model_name] == {
            "input": 100,
            "output": 25,
            "cache_read": 4,
            "cache_write": 2,
        }


async def test_declined_publish_reports_no_ready_event() -> None:
    """A publisher that declines must not announce a ready part."""

    class DecliningPublisher(PartPublisherPort):
        async def publish(
            self,
            context: PartContext,
            content: PageContent,
            widgets: Mapping[str, WidgetOutcome],
            directive_positions: Mapping[str, int],
        ) -> bool:
            return False

    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_outcomes={},
        publisher_factory=lambda _parts: DecliningPublisher(),
    )

    await harness.pipeline.process(case.part.id)

    part = await harness.parts.get(case.part.id)
    assert part is not None and part.status is PartStatus.ASSEMBLING
    assert ("part_ready", "published") not in harness.events
    assert [entry.op.value for entry in case.ledger.entries] == ["reserve"]
    assert harness.part_outcomes == ["failed"]


async def test_declined_publish_after_a_concurrent_publish_is_observed_as_published() -> None:
    """A part that a concurrent delivery published is ready, not failed."""

    class ConcurrentPublisher(PartPublisherPort):
        def __init__(self, parts: RecordingPartRepository) -> None:
            self._parts = parts

        async def publish(
            self,
            context: PartContext,
            content: PageContent,
            widgets: Mapping[str, WidgetOutcome],
            directive_positions: Mapping[str, int],
        ) -> bool:
            part = await self._parts.get(context.part_id)
            assert part is not None
            self._parts.store_record(replace(part, status=PartStatus.PUBLISHED))
            return False

    case = await build_recovery(PartStatus.QUEUED, 0)
    harness = await _harness(
        case,
        widget_outcomes={"w1": ready_widget(widget_directive("w1"))},
        quiz_outcomes={},
        publisher_factory=ConcurrentPublisher,
    )

    await harness.pipeline.process(case.part.id)

    assert harness.part_outcomes == ["published"]
