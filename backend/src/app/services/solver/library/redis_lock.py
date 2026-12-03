"""Redis distributed lock for normalize_library task."""

import asyncio
import logging
from collections.abc import Awaitable
from typing import Final, Protocol, cast
from uuid import uuid4

logger = logging.getLogger(__name__)


class RedisLockUnavailable(Exception):
    """Raised when Redis does not respond within the configured timeout.

    This is distinct from "lock held by another run" (acquire returns False).
    When this exception propagates, the weekly normalize_library task
    will fail (Celery FAILURE), making Redis unavailability visible
    to operators.
    """


class RedisLockClient(Protocol):
    """Minimal Redis client interface required by RedisLock."""

    async def set(self, name: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool | None: ...

    async def eval(self, script: str, numkeys: int, *keys_and_args: str) -> object: ...


LOCK_KEY: Final = "lock:normalize_library"
LOCK_TTL_SECONDS: Final = 3600

# Default timeout for Redis operations (connect + execute).
# 5 seconds is a reasonable balance: short enough to not block the
# weekly task indefinitely, long enough to tolerate transient network
# latency or GC pauses on the Redis side.
DEFAULT_REDIS_TIMEOUT_SECONDS: Final = 5.0

_RELEASE_SCRIPT = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"


class RedisLock:
    def __init__(
        self,
        redis: RedisLockClient,
        *,
        key: str = LOCK_KEY,
        ttl_seconds: int = LOCK_TTL_SECONDS,
        redis_timeout_seconds: float = DEFAULT_REDIS_TIMEOUT_SECONDS,
    ) -> None:
        self._redis = redis
        self._key = key
        self._ttl_seconds = ttl_seconds
        self._redis_timeout_seconds = redis_timeout_seconds
        self._token: str | None = None

    async def acquire(self) -> bool:
        """Attempt to acquire the lock.

        Returns:
            True if lock acquired, False if lock is held by another process.

        Raises:
            RedisLockUnavailable: If Redis does not respond within the timeout.
        """
        token = str(uuid4())
        try:
            acquired = await asyncio.wait_for(
                self._redis.set(self._key, token, nx=True, ex=self._ttl_seconds),
                timeout=self._redis_timeout_seconds,
            )
        except TimeoutError as exc:
            raise RedisLockUnavailable(
                f"Redis did not respond within {self._redis_timeout_seconds}s while acquiring lock"
            ) from exc

        if acquired:
            self._token = token
            return True
        return False

    async def release(self) -> None:
        """Release the lock if we hold it.

        If Redis times out, we log a warning and do not raise.
        The key has a TTL and will expire automatically.
        """
        if self._token is None:
            return
        try:
            await asyncio.wait_for(
                cast(Awaitable[int], self._redis.eval(_RELEASE_SCRIPT, 1, self._key, self._token)),
                timeout=self._redis_timeout_seconds,
            )
        except TimeoutError:
            logger.warning(
                "Redis timeout while releasing lock %s; key has TTL %ss and will expire automatically",
                self._key,
                self._ttl_seconds,
            )
        finally:
            self._token = None
