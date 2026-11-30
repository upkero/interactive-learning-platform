"""Real part processing pipeline (story 2.7.1).

Orchestrates: main_pass -> resolving -> assembling -> published.
Each status transition goes through the repository with expected previous status.
Widget and quiz directives are resolved concurrently with a shared deadline.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict, Unpack
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.pipeline.outcomes import WidgetOutcome
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.progress import ProgressEventType
from src.app.core.log_context import bind_log_context
from src.app.core.settings.pipeline import PipelineSettings
from src.app.exceptions.tasks import TaskDispatchError
from src.app.interfaces.notifications.service import DocumentNotifications
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol, DocumentRepositoryProtocol
from src.app.interfaces.services.pipeline_stages import (
    MainPassPort,
    PageAssemblerPort,
    PartContextLoaderPort,
    PartPublisherPort,
    QuizGeneratorPort,
    WidgetResolverPort,
)
from src.app.interfaces.services.progress_notifier import ProgressNotifier
from src.app.interfaces.services.task_dispatcher import TaskDispatcher
from src.app.observability.decision_log import DecisionLog
from src.app.observability.noop_metrics_collector import NoopMetricsCollector
from src.app.observability.usage_tracker import UsageTracker, bind_usage_tracker
from src.app.services.progress.messages import render_message
from src.app.services.progress.progress_notifier import PipelineProgressNotifier
from src.app.services.solver.pipeline.directive_resolver import resolve_directives

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _ProcessingState:
    published: bool = False


class _PartEventData(TypedDict):
    document_id: UUID
    part_id: UUID
    locale: str
    part_name: str


class _StageCounts(TypedDict, total=False):
    widgets: int
    quizzes: int


class ProcessingPipeline:
    """Real part processing pipeline for story 2.7.1.

    Requires a real WidgetResolverPort (story 2.4). No fallback/stub behavior.
    """

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        documents: Callable[[AsyncSession], DocumentRepositoryProtocol],
        notifier: ProgressNotifier,
        notifications: DocumentNotifications,
        dispatcher: TaskDispatcher,
        metrics: MetricsCollector | None = None,
        main_pass: MainPassPort,
        widget_resolver: WidgetResolverPort,
        quiz_generator: QuizGeneratorPort,
        page_assembler: PageAssemblerPort,
        publisher: PartPublisherPort,
        context_loader: PartContextLoaderPort,
        settings: PipelineSettings,
    ) -> None:
        self._session_factory = session_factory
        self._parts = parts
        self._documents = documents
        self._notifier = notifier
        self._notifications = notifications
        self._dispatcher = dispatcher
        self._metrics = metrics
        self._decisions = DecisionLog(metrics=metrics or NoopMetricsCollector())
        self._main_pass = main_pass
        self._widget_resolver = widget_resolver
        self._quiz_generator = quiz_generator
        self._page_assembler = page_assembler
        self._publisher = publisher
        self._context_loader = context_loader
        self._settings = settings
        self._pipeline_notifier = PipelineProgressNotifier(notifier)

    async def process(self, part_id: UUID) -> None:
        """Process one part from ``queued`` to ``published``.

        The part is picked up by a conditional transition ``queued -> main_pass``;
        a lost race (the part is already taken) is a silent exit. The
        widget and quiz deadline runs from the start of processing, and the
        publication owns its transaction. The duration of the processing is
        observed as ``part.processing_duration_seconds`` with the outcome
        ``published`` or ``failed``.
        """
        # Deadline from the START of processing (before any transition)
        deadline = asyncio.get_running_loop().time() + self._settings.widget_deadline_seconds
        started = time.perf_counter()
        accepted = False
        state = _ProcessingState()
        try:
            accepted = await self._transition(part_id, PartStatus.QUEUED, PartStatus.MAIN_PASS, bump_attempts=True)
            if not accepted:
                return

            context = await self._context_loader.load(part_id)
            document_id = str(context.document_id)
            tracker = UsageTracker(
                part_id=str(part_id),
                document_id=document_id,
                metrics=self._metrics,
                started=started,
            )

            with bind_log_context(document_id=document_id, part_id=str(part_id)), bind_usage_tracker(tracker):
                await self._run_stages(context, tracker, state, started, deadline)
        except BaseException:
            if accepted and not state.published:
                self._observe_part(time.perf_counter() - started, "failed")
            raise

    def _observe_part(self, duration: float, outcome: str) -> None:
        if self._metrics is not None:
            try:
                self._metrics.observe_histogram(
                    "part.processing_duration_seconds",
                    duration,
                    labels={"outcome": outcome},
                    buckets=(10, 30, 60, 120, 180, 240, 300, 330),
                )
            except Exception:
                logger.exception("metrics.part_observation_failed", extra={"outcome": outcome})

    async def _publish_outcome(self, part_id: UUID) -> str:
        """Outcome of a part that this delivery did not publish.

        The publisher can decline because a concurrent delivery has already
        published the part; then the part itself is ready and the observation
        is ``published``. Every other state (failed, cancelled, missing) means
        that the processing did not finish.
        """
        async with self._session_factory() as session:
            part = await self._parts(session).get(part_id)
        if part is not None and part.status is PartStatus.PUBLISHED:
            return "published"
        return "failed"

    async def _transition(
        self,
        part_id: UUID,
        expected: PartStatus,
        stage: PartStatus,
        *,
        bump_attempts: bool = False,
    ) -> bool:
        async with self._session_factory() as session, session.begin():
            transitioned = await self._parts(session).transition(
                part_id,
                frozenset({expected}),
                stage,
                bump_attempts=bump_attempts,
            )
        if not transitioned:
            logger.info("part.skip", extra={"part_id": str(part_id), "expected": expected.value})
        return transitioned

    async def _set_stage(
        self,
        event_data: _PartEventData,
        expected: PartStatus,
        stage: PartStatus,
        message_key: str,
        **params: Unpack[_StageCounts],
    ) -> bool:
        if not await self._transition(event_data["part_id"], expected, stage):
            return False
        await self._pipeline_notifier.stage(**event_data, stage=stage, message_key=message_key, **params)
        return True

    async def _run_stages(
        self,
        context: PartContext,
        tracker: UsageTracker,
        state: _ProcessingState,
        started: float,
        deadline: float,
    ) -> None:
        part_id = context.part_id
        event_data: _PartEventData = {
            "document_id": context.document_id,
            "part_id": part_id,
            "locale": context.locale,
            "part_name": str(context.part_number),
        }

        await self._pipeline_notifier.stage(**event_data, stage=PartStatus.MAIN_PASS, message_key="main_pass")
        with tracker.stage("main_pass"):
            main_pass_result = await self._main_pass.run(context.to_main_pass_input())

        directives = main_pass_result.draft.directives
        if not await self._set_stage(
            event_data,
            PartStatus.MAIN_PASS,
            PartStatus.RESOLVING,
            "found_directives",
            widgets=sum(directive.kind == "widget" for directive in directives),
            quizzes=sum(directive.kind == "quiz" for directive in directives),
        ):
            return

        async def report_widget_ready(ref: str, outcome: WidgetOutcome) -> None:
            await self._pipeline_notifier.widget_ready(
                **event_data,
                widget_ref=ref,
                title=outcome.title,
                status=outcome.status,
            )

        with tracker.stage("resolving"):
            resolution = await resolve_directives(
                context=context,
                main_pass_result=main_pass_result,
                widget_resolver=self._widget_resolver,
                quiz_generator=self._quiz_generator,
                settings=self._settings,
                deadline=deadline,
                on_widget_ready=report_widget_ready,
            )
        widgets = resolution.widgets
        quizzes = resolution.quizzes

        if not await self._set_stage(event_data, PartStatus.RESOLVING, PartStatus.ASSEMBLING, "assembling"):
            return

        # Build directive positions from main_pass_result (position in Markdown order)
        directive_positions = {directive.ref: index for index, directive in enumerate(directives)}

        # Stage 3: assembling
        with tracker.stage("assembling"):
            content = self._page_assembler.assemble(
                context=context,
                result=main_pass_result,
                widgets=widgets,
                quizzes=quizzes,
            )

        # Stage 4: publishing (atomic transaction)
        published = await self._publisher.publish(context, content, widgets, directive_positions)

        if not published:
            logger.info("part.skip_publish", extra={"part_id": str(part_id)})
            self._observe_part(time.perf_counter() - started, await self._publish_outcome(part_id))
            return

        state.published = True
        self._observe_part(time.perf_counter() - started, "published")
        try:
            self._decisions.part_summary(tracker.summary())
        except Exception:
            logger.exception("part.summary_failed")

        # After successful publish: part_ready (not separate PART_STATUS published)
        await self._pipeline_notifier.part_ready(
            **event_data,
            key_terms=main_pass_result.draft.key_terms,
        )

        await self._finish_document(context)

        # After commit: enqueue finish_pending_widgets if there are pending widgets
        has_pending = any(outcome.status == "pending" for outcome in widgets.values())
        if has_pending:
            try:
                await self._dispatcher.enqueue_finish_pending(part_id)
            except TaskDispatchError:
                logger.exception("part.enqueue_pending_widgets_failed", extra={"part_id": str(part_id)})

    async def _finish_document(self, context: PartContext) -> None:
        document_id = context.document_id
        # Only the delivery that commits the terminal transition emits completion.
        generation_start_index = context.part_index - context.part_number + 1
        async with self._session_factory() as session, session.begin():
            completed = await self._documents(session).refresh_status(
                document_id, generation_start_index=generation_start_index
            )
            run_published = completed is not None and await self._parts(session).has_published_since(
                document_id, generation_start_index
            )

        if completed is not None:
            document_status = completed.status.value
            await self._notifier.emit(
                document_id,
                ProgressEventType.DOCUMENT_DONE,
                part_id=None,
                stage=document_status,
                message=render_message(
                    context.locale,
                    ProgressEventType.DOCUMENT_DONE,
                    document_status,
                    {"outcome": "ready" if run_published else "failed"},
                ),
            )
            await self._notifications.on_document_finished(document_id)


__all__ = ["ProcessingPipeline"]
