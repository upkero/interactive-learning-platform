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
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import TERMINAL_DOCUMENT_STATUSES, PartStatus
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.ports import (
    MainPassPort,
    PageAssemblerPort,
    PartContextLoaderPort,
    PartPublisherPort,
    QuizGeneratorPort,
    WidgetResolverPort,
)
from src.app.contracts.progress import ProgressEventType
from src.app.core.log_context import bind_log_context
from src.app.core.settings.pipeline import PipelineSettings
from src.app.interfaces.notifications.service import DocumentNotifications
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol, DocumentRepositoryProtocol
from src.app.interfaces.repositories.users import UserRepositoryProtocol
from src.app.interfaces.services.progress_notifier import ProgressNotifier
from src.app.interfaces.services.task_dispatcher import TaskDispatcher
from src.app.observability.decision_log import DecisionLog
from src.app.observability.noop_metrics_collector import NoopMetricsCollector
from src.app.observability.usage_tracker import UsageTracker, bind_usage_tracker
from src.app.services.progress.messages import render_message
from src.app.services.progress.progress_notifier import PipelineProgressNotifier
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.pipeline.directive_resolver import DirectiveResolutionResult, resolve_directives

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _ProcessingState:
    published: bool = False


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
        ledger: QuotaLedger,
        notifier: ProgressNotifier,
        users: Callable[[AsyncSession], UserRepositoryProtocol],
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
        self._ledger = ledger
        self._notifier = notifier
        self._users = users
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
        a lost race (the part is already taken) is a silent exit. The stages
        main pass, resolving, assembling and publishing run inside one deadline
        budget, the widgets and the quizzes are resolved concurrently, and the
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
            # FIRST DB ACTION: conditional transition queued -> main_pass
            async with self._session_factory() as session, session.begin():
                parts_repo = self._parts(session)
                if not await parts_repo.transition(
                    part_id,
                    frozenset({PartStatus.QUEUED}),
                    PartStatus.MAIN_PASS,
                    bump_attempts=True,
                ):
                    logger.info("part.skip", extra={"part_id": str(part_id)})
                    return
                accepted = True
                part = await parts_repo.get(part_id)
                if part is None:
                    raise RuntimeError("Part disappeared after transition")
                document_id = part.document_id

            # Load context outside the transaction
            context = await self._context_loader.load(part_id)

            tracker = UsageTracker(
                part_id=str(part_id),
                document_id=str(document_id),
                metrics=self._metrics,
                started=started,
            )

            with bind_log_context(document_id=str(document_id), part_id=str(part_id)), bind_usage_tracker(tracker):
                await self._run_stages(context, document_id, tracker, state, started, deadline)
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

    async def _run_stages(
        self,
        context: PartContext,
        document_id: UUID,
        tracker: UsageTracker,
        state: _ProcessingState,
        started: float,
        deadline: float,
    ) -> None:
        part_id = context.part_id
        part_number = str(context.part_number)

        # Stage 1: main_pass
        await self._pipeline_notifier.stage(
            document_id=document_id,
            part_id=part_id,
            stage=PartStatus.MAIN_PASS,
            locale=context.locale,
            part_name=part_number,
            message_key="main_pass",
        )
        current = PartStatus.MAIN_PASS
        with tracker.stage("main_pass"):
            main_pass_result = await self._main_pass.run(context.to_main_pass_input())

        # Emit found_directives event AFTER transition to resolving
        # Transition to resolving
        async with self._session_factory() as session, session.begin():
            transitioned = await self._parts(session).transition(
                part_id,
                frozenset({current}),
                PartStatus.RESOLVING,
            )
            if not transitioned:
                logger.info("part.skip", extra={"part_id": str(part_id)})
                return
        current = PartStatus.RESOLVING

        # Now emit found_directives via PipelineProgressNotifier
        widget_count = sum(1 for d in main_pass_result.draft.directives if d.kind == "widget")
        quiz_count = sum(1 for d in main_pass_result.draft.directives if d.kind == "quiz")
        await self._pipeline_notifier.stage(
            document_id=document_id,
            part_id=part_id,
            stage=PartStatus.RESOLVING,
            locale=context.locale,
            part_name=part_number,
            message_key="found_directives",
            widgets=widget_count,
            quizzes=quiz_count,
        )

        # Stage 2: resolving (widgets + quizzes concurrently) with deadline
        with tracker.stage("resolving"):
            resolution: DirectiveResolutionResult = await resolve_directives(
                context=context,
                main_pass_result=main_pass_result,
                widget_resolver=self._widget_resolver,
                quiz_generator=self._quiz_generator,
                settings=self._settings,
                deadline=deadline,
            )
            widgets = resolution.widgets
            quizzes = resolution.quizzes

        # Emit widget_ready events for READY widgets only via PipelineProgressNotifier
        for ref, outcome in widgets.items():
            if outcome.status == "ready":
                await self._pipeline_notifier.widget_ready(
                    document_id=document_id,
                    part_id=part_id,
                    locale=context.locale,
                    part_name=part_number,
                    widget_ref=ref,
                    title=outcome.title,
                    status="ready",
                )

        # Transition to assembling
        async with self._session_factory() as session, session.begin():
            transitioned = await self._parts(session).transition(
                part_id,
                frozenset({current}),
                PartStatus.ASSEMBLING,
            )
            if not transitioned:
                logger.info("part.skip", extra={"part_id": str(part_id)})
                return
        current = PartStatus.ASSEMBLING

        await self._pipeline_notifier.stage(
            document_id=document_id,
            part_id=part_id,
            stage=PartStatus.ASSEMBLING,
            locale=context.locale,
            part_name=part_number,
            message_key="assembling",
        )

        # Build directive positions from main_pass_result (position in Markdown order)
        directive_positions = {
            directive.ref: index for index, directive in enumerate(main_pass_result.draft.directives)
        }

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
            document_id=document_id,
            part_id=part_id,
            locale=context.locale,
            part_name=part_number,
            key_terms=main_pass_result.draft.key_terms,
        )

        # Check if document is done - NEW session after commit
        document_status: str | None = None
        generation_start_index = 0
        async with self._session_factory() as session:
            documents_repo = self._documents(session)
            await documents_repo.refresh_status(document_id)
            document = await documents_repo.get(document_id)
            if document is not None and document.status in TERMINAL_DOCUMENT_STATUSES:
                document_status = document.status.value
                generation_start_index = document.generation_start_index

        if document_status is not None:
            async with self._session_factory() as session:
                parts_repo = self._parts(session)
                current_parts = [
                    item
                    for item in await parts_repo.list_by_document(document_id)
                    if item.index >= generation_start_index
                ]
                doc_outcome = (
                    "failed" if not any(item.status is PartStatus.PUBLISHED for item in current_parts) else "ready"
                )
            await self._notifier.emit(
                document_id,
                ProgressEventType.DOCUMENT_DONE,
                part_id=None,
                stage=document_status,
                message=render_message(
                    context.locale,
                    ProgressEventType.DOCUMENT_DONE,
                    document_status,
                    {"outcome": doc_outcome},
                ),
            )
            await self._notifications.on_document_finished(document_id)

        # After commit: enqueue finish_pending_widgets if there are pending widgets
        has_pending = any(outcome.status == "pending" for outcome in widgets.values())
        if has_pending:
            await self._dispatcher.enqueue_finish_pending(part_id)


__all__ = ["ProcessingPipeline"]
