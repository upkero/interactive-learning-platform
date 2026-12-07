"""Redis Streams implementation of the 1.7 progress event contract."""

import logging
from collections.abc import Awaitable
from typing import cast
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.app.contracts.documents.statuses import DocumentErrorCode
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.contracts.progress.event import MessageParams
from src.app.contracts.progress.stream import stream_key
from src.app.core.settings.progress import ProgressSettings

logger = logging.getLogger(__name__)

_PUBLISH_ONCE = """
local entry_id = redis.call('GET', KEYS[2])
if entry_id then
    return entry_id
end
entry_id = redis.call('XADD', KEYS[1], 'MAXLEN', '~', ARGV[1], '*', 'data', ARGV[3])
redis.call('EXPIRE', KEYS[1], ARGV[2])
redis.call('SET', KEYS[2], entry_id, 'EX', ARGV[2])
return entry_id
"""


class RedisProgressNotifier:
    """Publish JSON events with a bounded stream and renewable expiry."""

    def __init__(self, redis: Redis, settings: ProgressSettings) -> None:
        self._redis = redis
        self._settings = settings

    async def reset(self, document_id: UUID) -> None:
        try:
            await self._redis.delete(stream_key(document_id))
        except RedisError:
            logger.warning("Progress stream reset failed.", extra={"document_id": str(document_id)}, exc_info=True)

    async def publish(self, event: ProgressEvent) -> str | None:
        key = stream_key(event.document_id, event.generation_index)
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.xadd(
                    key,
                    {"data": event.to_json()},
                    maxlen=self._settings.stream_maxlen,
                    approximate=True,
                )
                pipe.expire(key, self._settings.stream_ttl_seconds)
                entry_id, _ = await pipe.execute()
        except RedisError:
            logger.warning(
                "Progress event was not published.", extra={"event_type": event.event_type.value}, exc_info=True
            )
            return None
        return str(entry_id)

    async def publish_once(self, event: ProgressEvent, event_id: UUID) -> str | None:
        key = stream_key(event.document_id, event.generation_index)
        try:
            entry_id = await cast(
                Awaitable[str | bytes],
                self._redis.eval(
                    _PUBLISH_ONCE,
                    2,
                    key,
                    f"{key}:event:{event_id}",
                    str(self._settings.stream_maxlen),
                    str(self._settings.stream_ttl_seconds),
                    event.to_json(),
                ),
            )
        except RedisError:
            logger.warning(
                "Durable progress event was not published.", extra={"event_id": str(event_id)}, exc_info=True
            )
            return None
        return entry_id.decode() if isinstance(entry_id, bytes) else entry_id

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
    ) -> str | None:
        return await self.publish(
            ProgressEvent(
                document_id=document_id,
                event_type=event_type,
                part_id=part_id,
                stage=stage,
                message_key=message_key,
                message_params=message_params if message_params is not None else {},
                error_code=error_code,
                key_terms=key_terms,
                generation_index=generation_index,
            )
        )
