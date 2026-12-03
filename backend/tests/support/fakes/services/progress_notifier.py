"""Recording fake for progress events."""

from collections.abc import Callable
from uuid import UUID

from src.app.contracts.documents.statuses import DocumentErrorCode
from src.app.contracts.progress import ProgressEvent, ProgressEventType


class FakeProgressNotifier:
    def __init__(self, *, committed: Callable[[], int] | None = None) -> None:
        self.events: list[tuple[UUID, ProgressEventType, UUID | None, str | None, str, tuple[str, ...] | None]] = []
        # Snapshot the caller's commit counter at emit time: events must only
        # leave the service after the transaction that produced them committed.
        self._committed = committed
        self.committed_at_emit: list[int | None] = []
        self.reset_calls: list[UUID] = []
        self.error_codes: list[DocumentErrorCode | None] = []
        self.key_terms_list: list[tuple[str, ...] | None] = []
        self._durable_ids: dict[UUID, str] = {}

    async def reset(self, document_id: UUID) -> None:
        self.reset_calls.append(document_id)

    async def publish_once(self, event: ProgressEvent, event_id: UUID) -> str | None:
        if event_id in self._durable_ids:
            return self._durable_ids[event_id]
        entry_id = await self.emit(
            event.document_id,
            event.event_type,
            part_id=event.part_id,
            stage=event.stage,
            message=event.message,
            error_code=event.error_code,
            key_terms=event.key_terms,
            generation_index=event.generation_index,
        )
        if entry_id is not None:
            self._durable_ids[event_id] = entry_id
        return entry_id

    async def emit(
        self,
        document_id: UUID,
        event_type: ProgressEventType,
        *,
        part_id: UUID | None = None,
        stage: str | None = None,
        message: str = "",
        error_code: DocumentErrorCode | None = None,
        key_terms: tuple[str, ...] | None = None,
        generation_index: int | None = None,
    ) -> str | None:
        self.committed_at_emit.append(self._committed() if self._committed is not None else None)
        self.events.append((document_id, event_type, part_id, stage, message, key_terms))
        self.error_codes.append(error_code)
        self.key_terms_list.append(key_terms)
        return f"{len(self.events)}-0"


class RecordingPipelineNotifier:
    """Fake for the pipeline notifier: type, stage, message and key terms.

    The pipeline notifier only cares about those four values, so the fake
    keeps them in a short tuple instead of the full event of the stream.
    """

    def __init__(self) -> None:
        self.events: list[tuple[ProgressEventType, str | None, str, tuple[str, ...] | None]] = []
        self.reset_calls: list[UUID] = []

    async def reset(self, document_id: UUID) -> None:
        self.reset_calls.append(document_id)

    async def emit(
        self,
        document_id: UUID,
        event_type: ProgressEventType,
        *,
        part_id: UUID | None = None,
        stage: str | None = None,
        message: str = "",
        error_code: DocumentErrorCode | None = None,
        key_terms: tuple[str, ...] | None = None,
        generation_index: int | None = None,
    ) -> str | None:
        self.events.append((event_type, stage, message, key_terms))
        return "0-0"
