"""In-memory terminal event storage for transaction-aware service tests."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from src.app.contracts.progress import ProgressEvent
from src.app.contracts.progress.pending_progress import PendingProgress
from src.app.interfaces.repositories.generation_progress import GenerationProgressStore


class FakeGenerationProgressRepository(GenerationProgressStore):
    def __init__(self) -> None:
        self.entries: list[PendingProgress] = []
        self.next_id = 0

    async def enqueue(self, generation_start_index: int, events: Sequence[ProgressEvent]) -> None:
        for event in events:
            self.next_id += 1
            self.entries.append(PendingProgress(self.next_id, generation_start_index, uuid4(), event))

    async def pending(self, document_id: UUID) -> Sequence[PendingProgress]:
        return [entry for entry in self.entries if entry.event.document_id == document_id]

    async def has_pending(self, document_id: UUID, generation_start_index: int) -> bool:
        return any(entry.generation_start_index == generation_start_index for entry in await self.pending(document_id))

    async def pending_documents(self, limit: int) -> Sequence[UUID]:
        return list(dict.fromkeys(entry.event.document_id for entry in self.entries))[:limit]

    async def remove(self, entry_id: int) -> None:
        self.entries = [entry for entry in self.entries if entry.id != entry_id]
