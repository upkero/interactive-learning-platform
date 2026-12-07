"""Read Redis Streams without blocking a terminal document forever."""

import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from uuid import UUID

from redis.asyncio import Redis

from src.app.contracts.documents.readable_document import RunOutcome
from src.app.contracts.documents.statuses import TERMINAL_DOCUMENT_STATUSES, DocumentStatus
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.contracts.progress.event import ProgressPayload
from src.app.contracts.progress.stream import stream_key
from src.app.contracts.progress.stream_entry import StreamEntry
from src.app.services.progress.messages import document_done_message_key, render_message


def _localized_entry(entry_id: str | bytes, payload: ProgressPayload, locale: str) -> StreamEntry:
    data: dict[str, object] = dict(payload)
    data.pop("message_key", None)
    data.pop("message_params", None)
    data["message"] = (
        render_message(locale, payload["message_key"], payload.get("message_params", {}))
        if "message_key" in payload
        else payload.get("message", "")
    )
    return StreamEntry(
        id=entry_id.decode() if isinstance(entry_id, bytes) else entry_id,
        type=payload.get("type", ProgressEventType.ERROR.value),
        data=json.dumps(data, ensure_ascii=False),
    )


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
            entries = [item for _, batch in response or () for item in batch]
            for entry_id, fields in entries:
                entry = _localized_entry(entry_id, json.loads(fields.get("data", fields.get(b"data", "{}"))), locale)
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
                    message_key=document_done_message_key(finished_status, run_outcome),
                )
                yield _localized_entry(cursor, event.to_payload(), locale)
                return
