"""Progress API used by the story 2.7 solver pipeline."""

from typing import Protocol
from uuid import UUID

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.progress import ProgressEvent, ProgressEventType


class PipelineProgressNotifier(Protocol):
    """Localized stage events with part-level widget throttling."""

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
    ) -> None: ...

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
    ) -> None: ...

    async def part_ready(
        self,
        *,
        document_id: UUID,
        part_id: UUID,
        locale: str,
        part_name: str,
        key_terms: tuple[str, ...],
    ) -> None: ...

    @staticmethod
    def part_failed(
        *,
        document_id: UUID,
        part_id: UUID,
        locale: str,
        part_name: str,
    ) -> ProgressEvent: ...


__all__ = ["PipelineProgressNotifier"]
