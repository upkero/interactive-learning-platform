"""Temporary deterministic pipeline for the published-content contract."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from uuid import UUID

from pydantic import JsonValue, TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.core.fixtures import PUBLISHED_PART_FIXTURE
from src.app.core.log_context import bind_log_context
from src.app.interfaces.notifications.service import DocumentNotifications
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol, DocumentRepositoryProtocol
from src.app.interfaces.repositories.generation_progress import GenerationProgressStore
from src.app.interfaces.repositories.users import UserRepositoryProtocol
from src.app.interfaces.services.generation_progress import GenerationProgressNotifier
from src.app.observability.decision_log import DecisionLog
from src.app.observability.noop_metrics_collector import NoopMetricsCollector
from src.app.observability.usage_tracker import UsageTracker, bind_usage_tracker
from src.app.services.progress.generation_progress import (
    GenerationProgressRelay,
    record_part_result,
)
from src.app.services.progress.messages import render_message
from src.app.services.quota.quota_ledger import QuotaLedger

logger = logging.getLogger(__name__)

_CONTENT_ADAPTER = TypeAdapter(dict[str, JsonValue])


@dataclass(slots=True)
class _ProcessingState:
    published: bool = False


class StubPipeline:
    """Publish deterministic sample content while the real solver is unavailable."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        documents: Callable[[AsyncSession], DocumentRepositoryProtocol],
        ledger: QuotaLedger,
        notifier: GenerationProgressNotifier,
        users: Callable[[AsyncSession], UserRepositoryProtocol],
        notifications: DocumentNotifications,
        metrics: MetricsCollector | None = None,
        delay: float = 2.0,
        outbox: Callable[[AsyncSession], GenerationProgressStore],
    ) -> None:
        self._session_factory = session_factory
        self._parts = parts
        self._documents = documents
        self._ledger = ledger
        self._notifier = notifier
        self._users = users
        self._outbox = outbox
        self._relay = GenerationProgressRelay(
            session_factory=session_factory,
            documents=documents,
            publisher=notifier,
            notifications=notifications,
            outbox=outbox,
        )
        self._metrics = metrics
        self._decisions = DecisionLog(metrics=metrics or NoopMetricsCollector())
        self._content: dict[str, JsonValue] | None = None
        self._delay = delay

    async def process(self, part_id: UUID) -> None:
        started = perf_counter()
        accepted = False
        state = _ProcessingState()
        try:
            async with self._session_factory() as session, session.begin():
                parts = self._parts(session)
                accepted = await parts.transition(
                    part_id, frozenset({PartStatus.QUEUED}), PartStatus.MAIN_PASS, bump_attempts=True
                )
                part = await parts.get(part_id)
                if accepted and part is None:
                    raise RuntimeError("Part disappeared after transition")
                if accepted and part is not None:
                    document = await self._documents(session).get(part.document_id)
                    locale = await self._users(session).get_locale_by_document(part.document_id)
                    start_index = document.generation_start_index if document is not None else 0
                    part_name = str(part.index - start_index + 1)
                    generation_index = document.progress_generation_index if document is not None else None
            if not accepted:
                logger.info("part.skip", extra={"part_id": str(part_id)})
                if part is not None and part.status is PartStatus.PUBLISHED:
                    await self._relay.flush(part.document_id)
                return
            assert part is not None
            document_id = part.document_id
            content = await self._load_content()
            tracker = UsageTracker(
                part_id=str(part_id), document_id=str(document_id), metrics=self._metrics, started=started
            )

            with bind_log_context(document_id=str(document_id), part_id=str(part_id)), bind_usage_tracker(tracker):
                await self._run_stages(
                    document_id,
                    part_id,
                    part.index,
                    content,
                    locale,
                    part_name,
                    tracker,
                    state,
                    started,
                    generation_index,
                )
        except BaseException:
            if accepted and not state.published:
                self._observe_part(perf_counter() - started, "failed")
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

    async def _load_content(self) -> dict[str, JsonValue]:
        """Read and validate the fixture once for this pipeline instance."""
        if self._content is not None:
            return self._content
        raw = await asyncio.to_thread(PUBLISHED_PART_FIXTURE.read_text, encoding="utf-8")
        try:
            fixture = json.loads(raw)
            content = _CONTENT_ADAPTER.validate_python(fixture["content"])
        except (json.JSONDecodeError, KeyError, TypeError, ValidationError) as exc:
            raise RuntimeError(f"Invalid published part fixture {PUBLISHED_PART_FIXTURE}: {exc}") from exc
        if (
            content.get("schema_version") != 1
            or not isinstance(content.get("title"), str)
            or not isinstance(content.get("markdown"), str)
            or not isinstance(content.get("widgets"), dict)
            or not isinstance(content.get("quizzes"), list)
            or not isinstance(content.get("answer_keys"), dict)
        ):
            raise RuntimeError(
                f"Invalid published part fixture {PUBLISHED_PART_FIXTURE}: "
                "expected schema_version=1, title, markdown, widgets, quizzes and answer_keys"
            )
        self._content = content
        return content

    async def _run_stages(
        self,
        document_id: UUID,
        part_id: UUID,
        part_index: int,
        content: dict[str, JsonValue],
        locale: str,
        part_name: str,
        tracker: UsageTracker,
        state: _ProcessingState,
        started: float,
        generation_index: int | None,
    ) -> None:
        def part_event(event_type: ProgressEventType, stage: str | None = None) -> ProgressEvent:
            return ProgressEvent(
                document_id,
                event_type,
                part_id=part_id,
                stage=stage,
                message=render_message(locale, event_type, stage, {"part": part_name}),
            )

        async def emit_status(stage: PartStatus) -> None:
            event = part_event(ProgressEventType.PART_STATUS, stage.value)
            await self._notifier.emit(
                event.document_id,
                event.event_type,
                part_id=event.part_id,
                stage=event.stage,
                message=event.message,
                generation_index=generation_index,
            )

        await emit_status(PartStatus.MAIN_PASS)
        current = PartStatus.MAIN_PASS
        for next_status in (PartStatus.RESOLVING, PartStatus.ASSEMBLING, PartStatus.PUBLISHED):
            # Time spent in the current stage, before transitioning to the next status.
            with tracker.stage(current.value):
                await asyncio.sleep(self._delay)
            async with self._session_factory() as session, session.begin():
                parts = self._parts(session)
                transitioned = await parts.transition(
                    part_id,
                    frozenset({current}),
                    next_status,
                    content=content if next_status is PartStatus.PUBLISHED else None,
                )
                if not transitioned:
                    logger.info("part.skip", extra={"part_id": str(part_id)})
                    return
                if next_status is PartStatus.PUBLISHED:
                    await self._ledger.charge(session, part_id=part_id)
                    await record_part_result(
                        documents=self._documents(session),
                        parts=parts,
                        outbox=self._outbox(session),
                        part_index=part_index,
                        locale=locale,
                        events=(
                            part_event(ProgressEventType.PART_STATUS, next_status.value),
                            part_event(ProgressEventType.PART_READY),
                        ),
                    )
            if next_status is PartStatus.PUBLISHED:
                state.published = True
                self._observe_part(perf_counter() - started, "published")
                try:
                    self._decisions.part_summary(tracker.summary())
                except Exception:
                    logger.exception("part.summary_failed")
                await self._relay.flush(document_id)
            else:
                await emit_status(next_status)
            current = next_status
