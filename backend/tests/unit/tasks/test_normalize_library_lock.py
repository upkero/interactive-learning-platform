"""Tests for normalize_library Redis lock."""

import asyncio

import pytest

from src.app.services.solver.library.redis_lock import LOCK_KEY, LOCK_TTL_SECONDS, RedisLock
from src.app.tasks.maintenance import run_normalize_library


class FakeRedis:
    """In-memory fake Redis for testing lock behavior."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}
        self._last_set_ex: int | None = None

    async def set(
        self,
        name: str,
        value: str,
        nx: bool = False,
        ex: int | None = None,
        **kwargs: object,
    ) -> bool:
        self._last_set_ex = ex
        if nx and name in self._data:
            return False
        self._data[name] = value
        return True

    async def get(self, key: str) -> str | None:
        return self._data.get(key)

    async def delete(self, key: str) -> int:
        if key in self._data:
            del self._data[key]
            return 1
        return 0

    async def eval(self, script: str, num_keys: int, *keys_and_args: str) -> int:
        key = keys_and_args[0]
        token = keys_and_args[1]
        if self._data.get(key) == token:
            del self._data[key]
            return 1
        return 0

    @property
    def last_set_ex(self) -> int | None:
        return self._last_set_ex


class FakeNormalizer:
    """Fake normalizer that tracks call count."""

    def __init__(self) -> None:
        self._call_count = 0

    async def run(self) -> object:
        self._call_count += 1
        await asyncio.sleep(0)  # Yield to allow other tasks to run
        return None

    @property
    def call_count(self) -> int:
        return self._call_count


class FakeContainer:
    """Fake ApplicationContainer for testing."""

    def __init__(self, redis: FakeRedis) -> None:
        self.redis_client = redis
        self.library_normalizer = FakeNormalizer()
        self._closed = False

    async def close(self) -> None:
        self._closed = True


pytestmark = pytest.mark.unit


async def test_redis_lock_acquire_release() -> None:
    """Test basic acquire/release semantics."""
    redis = FakeRedis()
    lock = RedisLock(redis, key=LOCK_KEY, ttl_seconds=LOCK_TTL_SECONDS)

    # First acquire succeeds
    acquired = await lock.acquire()
    assert acquired is True
    assert await redis.get(LOCK_KEY) == lock._token
    # Verify SET was called with NX=True and EX=LOCK_TTL_SECONDS
    assert redis.last_set_ex == LOCK_TTL_SECONDS

    # Second acquire with same key fails
    lock2 = RedisLock(redis, key=LOCK_KEY, ttl_seconds=LOCK_TTL_SECONDS)
    acquired2 = await lock2.acquire()
    assert acquired2 is False

    # Release by first lock succeeds
    await lock.release()
    assert await redis.get(LOCK_KEY) is None

    # Release by second lock (no token) is no-op
    await lock2.release()
    assert await redis.get(LOCK_KEY) is None

    # Release again is safe (no-op)
    await lock.release()
    assert await redis.get(LOCK_KEY) is None


async def test_redis_lock_release_only_own_token() -> None:
    """Release only deletes key if token matches."""
    redis = FakeRedis()
    lock1 = RedisLock(redis, key=LOCK_KEY, ttl_seconds=LOCK_TTL_SECONDS)
    lock2 = RedisLock(redis, key=LOCK_KEY, ttl_seconds=LOCK_TTL_SECONDS)

    await lock1.acquire()
    token1 = lock1._token
    assert token1 is not None

    # lock2 tries to acquire but fails
    await lock2.acquire()
    assert lock2._token is None

    # lock2 releases - should not delete lock1's key
    await lock2.release()
    assert await redis.get(LOCK_KEY) == token1

    # lock1 releases - should delete
    await lock1.release()
    assert await redis.get(LOCK_KEY) is None


async def test_redis_lock_release_without_acquire_is_noop() -> None:
    """Release without prior acquire is a no-op."""
    redis = FakeRedis()
    lock = RedisLock(redis, key=LOCK_KEY, ttl_seconds=LOCK_TTL_SECONDS)

    # Should not raise
    await lock.release()
    assert await redis.get(LOCK_KEY) is None


async def test_run_normalize_library_single_call() -> None:
    """Normalizer called exactly once when lock acquired."""
    redis = FakeRedis()
    container = FakeContainer(redis)

    await run_normalize_library(container)

    assert container.library_normalizer.call_count == 1
    assert await redis.get(LOCK_KEY) is None  # lock released


async def test_run_normalize_library_concurrent_only_one_runs() -> None:
    """Two concurrent runs: normalizer called exactly once."""
    redis = FakeRedis()
    container1 = FakeContainer(redis)
    container2 = FakeContainer(redis)

    await asyncio.gather(
        run_normalize_library(container1),
        run_normalize_library(container2),
    )

    # Exactly one call total
    total_calls = container1.library_normalizer.call_count + container2.library_normalizer.call_count
    assert total_calls == 1

    # Lock released after both complete
    assert await redis.get(LOCK_KEY) is None


async def test_run_normalize_library_logs_when_locked(caplog: pytest.LogCaptureFixture) -> None:
    """Skipped run logs informative message when lock is held."""
    import logging

    redis = FakeRedis()
    container1 = FakeContainer(redis)
    container2 = FakeContainer(redis)

    # Run both concurrently - second should be skipped
    caplog.set_level(logging.INFO)
    await asyncio.gather(
        run_normalize_library(container1),
        run_normalize_library(container2),
    )

    assert any("normalize_library_skipped_lock_held" in record.message for record in caplog.records)
    # One of them should have been skipped
    total_calls = container1.library_normalizer.call_count + container2.library_normalizer.call_count
    assert total_calls == 1
