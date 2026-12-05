"""Progress events for the document stream."""

from typing import Protocol
from uuid import UUID

from src.app.contracts.documents.statuses import DocumentErrorCode
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.contracts.progress.event import MessageParams


class DurableProgressPublisher(Protocol):
    async def publish_once(self, event: ProgressEvent, event_id: UUID) -> str | None:
        """Append a durable event or acknowledge an earlier append of the same event."""
        ...


class ProgressNotifier(Protocol):
    async def reset(self, document_id: UUID) -> None: ...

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
    ) -> str | None: ...
