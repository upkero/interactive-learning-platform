"""Read Redis Streams without blocking a terminal document forever."""

from collections.abc import AsyncGenerator, Awaitable, Callable
from uuid import UUID

from redis.asyncio import Redis

from src.app.contracts.documents.readable_document import RunOutcome
from src.app.contracts.documents.statuses import TERMINAL_DOCUMENT_STATUSES, DocumentStatus
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.contracts.progress.stream import stream_key
from src.app.contracts.progress.stream_entry import StreamEntry
from src.app.services.progress.messages import render_message


class ProgressReader:
    def __init__(self, redis: Redis, has_pending: Callable[[UUID, int], Awaitable[bool]] | None = None) -> None:
        self._redis = redis
        self._has_pending = has_pending

    async def follow(
        self,
        document_id: UUID,
        cursor: str,
        *,
        finished_status: DocumentStatus,
        run_outcome: RunOutcome,
        locale: str = "ru",
        generation_start_index: int = 0,
        generation_index: int | None = None,
    ) -> AsyncGenerator[StreamEntry, None]:
        key = stream_key(document_id, generation_index)
        terminal = finished_status in TERMINAL_DOCUMENT_STATUSES
        pending: bool | None = None
        while True:
            # A finished document can have a live stream with a missing final event.
            # Drain its remaining history immediately and then close.
            block = None if terminal and not pending else 15_000
            response = await self._redis.xread({key: cursor}, block=block, count=100)
            entries = [
                StreamEntry.from_redis(entry_id, fields) for _, batch in response or () for entry_id, fields in batch
            ]
            for entry in entries:
                cursor = entry.id
                yield entry
                if entry.type == ProgressEventType.DOCUMENT_DONE.value:
                    return
            if terminal and len(entries) < 100:
                if self._has_pending is not None and pending is not False:
                    pending = await self._has_pending(document_id, generation_start_index)
                    # Read again after seeing an empty outbox. Its last batch may
                    # have reached Redis between this read and the database check.
                    continue
                event = ProgressEvent(
                    document_id,
                    ProgressEventType.DOCUMENT_DONE,
                    stage=finished_status.value,
                    message=render_message(
                        locale, ProgressEventType.DOCUMENT_DONE, finished_status.value, {"outcome": run_outcome}
                    ),
                )
                yield StreamEntry(id=cursor, type=event.event_type.value, data=event.to_json())
                return
