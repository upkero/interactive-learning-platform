"""Storage for generation progress waiting to be published."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.progress import ProgressEvent
from src.app.contracts.progress.pending_progress import PendingProgress
from src.app.models.generation_progress import GenerationProgressEntry


class GenerationProgressRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(self, generation_start_index: int, events: Sequence[ProgressEvent]) -> None:
        self._session.add_all(
            GenerationProgressEntry(
                document_id=event.document_id,
                generation_start_index=generation_start_index,
                payload=event.to_payload(),
            )
            for event in events
        )
        await self._session.flush()

    async def pending(self, document_id: UUID, generation_start_index: int) -> Sequence[PendingProgress]:
        stmt = (
            select(GenerationProgressEntry)
            .where(
                GenerationProgressEntry.document_id == document_id,
                GenerationProgressEntry.generation_start_index == generation_start_index,
            )
            .order_by(GenerationProgressEntry.id)
        )
        return [
            PendingProgress(entry.id, entry.event_id, ProgressEvent.from_payload(document_id, entry.payload))
            for entry in await self._session.scalars(stmt)
        ]

    async def has_pending(self, document_id: UUID, generation_start_index: int) -> bool:
        stmt = select(
            select(GenerationProgressEntry.id)
            .where(
                GenerationProgressEntry.document_id == document_id,
                GenerationProgressEntry.generation_start_index == generation_start_index,
            )
            .exists()
        )
        return bool(await self._session.scalar(stmt))

    async def pending_documents(self, limit: int) -> Sequence[UUID]:
        stmt = (
            select(GenerationProgressEntry.document_id)
            .group_by(GenerationProgressEntry.document_id)
            .order_by(func.min(GenerationProgressEntry.id))
            .limit(limit)
        )
        return (await self._session.scalars(stmt)).all()

    async def delete_older(self, document_id: UUID, generation_start_index: int) -> None:
        await self._session.execute(
            delete(GenerationProgressEntry).where(
                GenerationProgressEntry.document_id == document_id,
                GenerationProgressEntry.generation_start_index < generation_start_index,
            )
        )

    async def remove(self, entry_id: int) -> None:
        await self._session.execute(delete(GenerationProgressEntry).where(GenerationProgressEntry.id == entry_id))
