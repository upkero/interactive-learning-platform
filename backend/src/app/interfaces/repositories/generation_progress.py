"""Transactional storage for progress waiting to be published."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from src.app.contracts.progress import ProgressEvent
from src.app.contracts.progress.pending_progress import PendingProgress


class GenerationProgressStore(Protocol):
    async def enqueue(self, generation_start_index: int, events: Sequence[ProgressEvent]) -> None: ...

    async def pending(self, document_id: UUID, generation_start_index: int) -> Sequence[PendingProgress]: ...

    async def has_pending(self, document_id: UUID, generation_start_index: int) -> bool: ...

    async def pending_documents(self, limit: int) -> Sequence[UUID]: ...

    async def delete_older(self, document_id: UUID, generation_start_index: int) -> None: ...

    async def remove(self, entry_id: int) -> None: ...
