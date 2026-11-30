"""In-memory terminal event storage for transaction-aware service tests."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from src.app.contracts.progress import ProgressEvent
from src.app.contracts.progress.pending_progress import PendingProgress
from src.app.interfaces.repositories.generation_progress import GenerationProgressStore


class FakeGenerationProgressRepository(GenerationProgressStore):
    def __init__(self) -> None:
        self.entries: list[tuple[int, PendingProgress]] = []
        self.next_id = 0

    async def enqueue(self, generation_start_index: int, events: Sequence[ProgressEvent]) -> None:
        for event in events:
            self.next_id += 1
            entry = PendingProgress(self.next_id, uuid4(), event)
            self.entries.append((generation_start_index, entry))

    async def pending(self, document_id: UUID, generation_start_index: int) -> Sequence[PendingProgress]:
        return [
            entry
            for start, entry in self.entries
            if entry.event.document_id == document_id and start == generation_start_index
        ]

    async def has_pending(self, document_id: UUID, generation_start_index: int) -> bool:
        return bool(await self.pending(document_id, generation_start_index))

    async def pending_documents(self, limit: int) -> Sequence[UUID]:
        return list(dict.fromkeys(entry.event.document_id for _, entry in self.entries))[:limit]

    async def delete_older(self, document_id: UUID, generation_start_index: int) -> None:
        self.entries = [
            (start, entry)
            for start, entry in self.entries
            if entry.event.document_id != document_id or start >= generation_start_index
        ]

    async def remove(self, entry_id: int) -> None:
        self.entries = [(start, entry) for start, entry in self.entries if entry.id != entry_id]
