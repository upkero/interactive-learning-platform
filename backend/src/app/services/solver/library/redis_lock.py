"""Redis distributed lock for normalize_library task."""

from collections.abc import Awaitable
from typing import Final, Protocol, cast
from uuid import uuid4


class RedisLockClient(Protocol):
    """Minimal Redis client interface required by RedisLock."""

    async def set(self, name: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool | None: ...

    async def eval(self, script: str, numkeys: int, *keys_and_args: str) -> object: ...


LOCK_KEY: Final = "lock:normalize_library"
LOCK_TTL_SECONDS: Final = 3600

_RELEASE_SCRIPT = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"


class RedisLock:
    def __init__(self, redis: RedisLockClient, *, key: str = LOCK_KEY, ttl_seconds: int = LOCK_TTL_SECONDS) -> None:
        self._redis = redis
        self._key = key
        self._ttl_seconds = ttl_seconds
        self._token: str | None = None

    async def acquire(self) -> bool:
        token = str(uuid4())
        acquired = await self._redis.set(self._key, token, nx=True, ex=self._ttl_seconds)
        if acquired:
            self._token = token
            return True
        return False

    async def release(self) -> None:
        if self._token is None:
            return
        await cast(Awaitable[int], self._redis.eval(_RELEASE_SCRIPT, 1, self._key, self._token))
        self._token = None
