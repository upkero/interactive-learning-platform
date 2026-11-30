"""PipelineProgressNotifier for 2.7 stage events with throttling."""

import asyncio
import time
from uuid import UUID

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.interfaces.services.progress_notifier import ProgressNotifier
from src.app.services.progress.messages import render_stage_message

_WIDGET_THROTTLE_SECONDS = 2.0


class PipelineProgressNotifier:
    """Implements 2.7 stage events on top of ProgressNotifier.emit.

    Provides stage(), widget_ready(), part_ready(), part_failed() methods
    with proper throttling for widget_ready events (max 1 per 2 seconds per part).
    """

    def __init__(self, base_notifier: ProgressNotifier, throttle_seconds: float = _WIDGET_THROTTLE_SECONDS) -> None:
        self._base = base_notifier
        self._throttle = throttle_seconds
        self._last_widget_time: dict[UUID, float] = {}
        self._last_widget_event: dict[UUID, tuple[str, str]] = {}  # (widget_ref, title) for logging
        self._lock = asyncio.Lock()

    async def stage(
        self,
        *,
        document_id: UUID,
        part_id: UUID,
        locale: str,
        part_name: str,
        stage: PartStatus,
        message_key: str,
        event_type: ProgressEventType | None = None,
        generation_index: int | None = None,
        **params: object,
    ) -> None:
        """Emit a stage transition event (main_pass, resolving, assembling, published).

        For main_pass and assembling, uses PART_STATUS event type.
        For resolving, uses STAGE event type.
        """
        params_with_part = dict(params)
        params_with_part["part"] = params_with_part.get("part", part_name)

        message = render_stage_message(locale, message_key, params_with_part)

        # Determine event type based on stage
        if event_type is not None:
            chosen_event_type = event_type
        elif stage in (PartStatus.MAIN_PASS, PartStatus.ASSEMBLING):
            chosen_event_type = ProgressEventType.PART_STATUS
        else:
            chosen_event_type = ProgressEventType.STAGE

        await self._base.emit(
            document_id,
            chosen_event_type,
            part_id=part_id,
            stage=stage.value,
            message=message,
            generation_index=generation_index,
        )

    async def widget_ready(
        self,
        *,
        document_id: UUID,
        part_id: UUID,
        locale: str,
        part_name: str,
        widget_ref: str,
        title: str,
        status: str,
        generation_index: int | None = None,
    ) -> None:
        """Emit a widget ready event with throttling.

        First event for a widget passes through immediately.
        Subsequent events within throttle period are skipped to avoid log spam.
        Throttling does not block the pipeline.
        """
        async with self._lock:
            now = time.monotonic()
            last_time = self._last_widget_time.get(part_id, 0)

            if now - last_time < self._throttle:
                # Check if this is the first event for this widget
                last_widget = self._last_widget_event.get(part_id)
                if last_widget == (widget_ref, title):
                    # Same widget, within throttle - skip
                    return
                # Different widget, within throttle - still skip to avoid spam
                return

            self._last_widget_time[part_id] = now
            self._last_widget_event[part_id] = (widget_ref, title)

        message = render_stage_message(
            locale,
            "widget_ready",
            {"widget_title": title},
        )

        # For ready widgets, use STAGE event type with stage="resolving"
        # For fallback/error, use ERROR event type with stage="failed"
        if status == "ready":
            event_type = ProgressEventType.STAGE
            stage_value = PartStatus.RESOLVING.value
        else:
            event_type = ProgressEventType.ERROR
            stage_value = PartStatus.FAILED.value

        await self._base.emit(
            document_id,
            event_type,
            part_id=part_id,
            stage=stage_value,
            message=message,
            generation_index=generation_index,
        )

    async def part_ready(
        self,
        *,
        document_id: UUID,
        part_id: UUID,
        locale: str,
        part_name: str,
        key_terms: tuple[str, ...],
    ) -> None:
        """Emit part_ready event after successful publication."""
        event = self.part_ready_event(
            document_id=document_id,
            part_id=part_id,
            locale=locale,
            part_name=part_name,
            key_terms=key_terms,
        )
        await self._base.emit(
            event.document_id,
            event.event_type,
            part_id=event.part_id,
            stage=event.stage,
            message=event.message,
            key_terms=event.key_terms,
        )

    @staticmethod
    def part_ready_event(
        *, document_id: UUID, part_id: UUID, locale: str, part_name: str, key_terms: tuple[str, ...]
    ) -> ProgressEvent:
        return ProgressEvent(
            document_id,
            ProgressEventType.PART_READY,
            part_id=part_id,
            stage=PartStatus.PUBLISHED.value,
            message=render_stage_message(locale, "part_ready_msg", {"part": part_name}),
            key_terms=key_terms,
        )

    @staticmethod
    def part_failed(*, document_id: UUID, part_id: UUID, locale: str, part_name: str) -> ProgressEvent:
        """Build the error for callers that publish only after committing."""
        return ProgressEvent(
            document_id,
            ProgressEventType.ERROR,
            part_id=part_id,
            stage=PartStatus.FAILED.value,
            message=render_stage_message(locale, "part_failed_msg", {"part": part_name}),
        )
