"""Commit generation state and relay progress in transaction order."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.interfaces.notifications.service import DocumentNotifications
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol, DocumentRepositoryProtocol
from src.app.interfaces.repositories.generation_progress import GenerationProgressStore
from src.app.interfaces.services.progress_notifier import DurableProgressPublisher
from src.app.services.progress.messages import render_message

logger = logging.getLogger(__name__)


async def record_part_result(
    *,
    documents: DocumentRepositoryProtocol,
    parts: DocumentPartRepositoryProtocol,
    outbox: GenerationProgressStore,
    part_index: int,
    locale: str,
    events: Sequence[ProgressEvent],
) -> None:
    """Queue events and finalize the generation inside the part's transaction."""
    document_id = events[0].document_id
    # Every terminal transition takes this lock before reserving the next outbox
    # position. The last transition observes the committed events of its peers.
    document = await documents.lock(document_id)
    if document is None or part_index < document.generation_start_index:
        return
    start = document.generation_start_index
    completed = await documents.refresh_status(document_id, generation_start_index=start)
    if completed is not None:
        stage = completed.status.value
        run_published = await parts.has_published_since(document_id, start)
        done = ProgressEvent(
            document_id,
            ProgressEventType.DOCUMENT_DONE,
            stage=stage,
            message=render_message(
                locale, ProgressEventType.DOCUMENT_DONE, stage, {"outcome": "ready" if run_published else "failed"}
            ),
        )
        events = [*events, done]
    await outbox.enqueue(start, events)


class GenerationProgressRelay:
    """Publish one document's pending events in order; leave failures for retry."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        documents: Callable[[AsyncSession], DocumentRepositoryProtocol],
        publisher: DurableProgressPublisher,
        notifications: DocumentNotifications,
        outbox: Callable[[AsyncSession], GenerationProgressStore],
    ) -> None:
        self._session_factory = session_factory
        self._documents = documents
        self._publisher = publisher
        self._notifications = notifications
        self._outbox = outbox

    async def flush(self, document_id: UUID) -> None:
        completed = False
        async with self._session_factory() as session, session.begin():
            # Serialize relays to preserve order within each generation stream.
            document = await self._documents(session).lock(document_id)
            if document is None:
                return
            outbox = self._outbox(session)
            pending = await outbox.pending(document_id)
            first_scoped = document.scoped_progress_from_index
            # Before deployment, only the most recent legacy run owned the shared stream.
            legacy_start = (
                document.generation_start_index
                if first_scoped is None
                else max(
                    (entry.generation_start_index for entry in pending if entry.generation_start_index < first_scoped),
                    default=None,
                )
            )
            # An already subscribed SSE client may still be draining an older run.
            for entry in pending:
                generation_index = document.progress_stream_index(entry.generation_start_index)
                if generation_index is None and entry.generation_start_index != legacy_start:
                    await outbox.remove(entry.id)
                    continue
                event = replace(entry.event, generation_index=generation_index)
                if await self._publisher.publish_once(event, entry.event_id) is None:
                    break
                await outbox.remove(entry.id)
                completed |= (
                    entry.generation_start_index == document.generation_start_index
                    and event.event_type is ProgressEventType.DOCUMENT_DONE
                )
        if completed:
            await self._notifications.on_document_finished(document_id)

    async def flush_pending(self, limit: int) -> None:
        async with self._session_factory() as session:
            document_ids = await self._outbox(session).pending_documents(limit)
        for document_id in document_ids:
            try:
                await self.flush(document_id)
            except Exception:
                logger.exception("progress.flush_failed", extra={"document_id": str(document_id)})

    async def has_pending(self, document_id: UUID, generation_start_index: int) -> bool:
        async with self._session_factory() as session:
            return await self._outbox(session).has_pending(document_id, generation_start_index)
