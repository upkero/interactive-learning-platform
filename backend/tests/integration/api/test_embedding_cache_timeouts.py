"""Integration tests for embedding cache Redis timeouts against real Redis (story 2.3).

Tests the actual client configuration with a live Redis instance.

Uses dedicated test databases (DB 8 for cache) to avoid polluting production cache (DB 3)
and isolation test databases (DB 4-7). Keys are unique per test run and cleaned up.
"""

import os
import socket
import time
from collections.abc import Sequence
from uuid import uuid4

import pytest
import redis.asyncio as aioredis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from src.app.bootstrap import container as container_module
from src.app.bootstrap.container import ApplicationContainer
from src.app.core.settings.embeddings import EmbeddingsSettings, get_embeddings_settings
from src.app.embeddings.base import Embedder
from src.app.services.solver.search.embedding_service import EmbeddingService
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector

pytestmark = pytest.mark.integration

# Redis URL with default host/port, DBs allocated specifically for this test
ILP_TEST_REDIS_URL = os.environ.get("ILP_TEST_REDIS_URL", "redis://localhost:6379").strip()

# Dedicated DB index for complete isolation: avoid 0-3 (CI/prod) and 4-7 (isolation test).
# The variable name differs from the isolation test's ILP_TEST_DB_CACHE on purpose:
# both suites must be able to use their own cache database at the same time.
_DB_CACHE = int(os.environ.get("ILP_TEST_DB_CACHE_TIMEOUTS", "8"))

# Probe and cleanup clients use the production connect timeout (3.0 s). On hosts
# that resolve "localhost" to ::1 first, the IPv4 fallback takes ~2.05 s, so a
# 1 s probe reports a false "Redis unavailable" and silently skips the suite.
_PROBE_CONNECT_TIMEOUT = 3.0


def _check_redis_url_validation() -> None:
    """Verify that ILP_TEST_REDIS_URL does not contain a DB number in its path."""
    from urllib.parse import urlsplit

    path = urlsplit(ILP_TEST_REDIS_URL).path.strip("/")
    if path:
        pytest.fail(
            f"ILP_TEST_REDIS_URL must not contain a DB number: {ILP_TEST_REDIS_URL}. "
            f"Use host:port only; DBs are assigned via ILP_TEST_DB_* environment variables."
        )


def _redis_uri(db: int) -> str:
    """Build Redis URI for given DB index."""
    return f"{ILP_TEST_REDIS_URL}/{db}"


async def _check_redis_available() -> bool:
    """Check if Redis is available on the test URL."""
    try:
        client = aioredis.from_url(  # type: ignore[no-untyped-call]
            _redis_uri(_DB_CACHE),
            socket_connect_timeout=_PROBE_CONNECT_TIMEOUT,
            socket_timeout=1,
            retry=Retry(NoBackoff(), 0),
        )
        await client.ping()
        await client.aclose()
        return True
    except (ConnectionRefusedError, OSError, TimeoutError, RedisError):
        return False


@pytest.fixture(scope="module")
async def redis_available() -> bool:
    _check_redis_url_validation()
    available = await _check_redis_available()
    if not available:
        if os.environ.get("CI"):
            pytest.fail("Redis required for embedding cache timeout integration test")
        pytest.skip("Redis not available on test database")
    return True


class FakeEmbedder(Embedder):
    """Deterministic vector per text; records every model call."""

    model_name = "fake-model"
    dimension = 4

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[float(i) for i in range(self.dimension)] for _ in texts]


def _make_cache_key(model: str, revision: str, text: str) -> str:
    """Generate cache key in production format: emb:{model}:{revision}:{sha256}."""
    from hashlib import sha256

    return f"emb:{model}:{revision}:{sha256(text.encode()).hexdigest()}"


async def test_container_client_ping_succeeds(
    redis_available: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Container embeddings_redis client PING succeeds against real Redis.

    This is the integration test that specifically catches the retry_on_connect
    TypeError bug from redis-py 6.4.0.
    """
    # Use unique test key prefix to avoid collisions
    settings = EmbeddingsSettings(
        cache_redis_url=_redis_uri(_DB_CACHE),
        cache_socket_connect_timeout_seconds=3.0,
        cache_socket_timeout_seconds=1.0,
        _env_file=None,
    )

    monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
    get_embeddings_settings.cache_clear()

    try:
        container = ApplicationContainer()
        client = container.embeddings_redis

        # PING must succeed (no retry_on_connect TypeError)
        result = await client.ping()
        assert result is True

        # Verify connection kwargs
        pool = client.connection_pool
        assert pool.connection_kwargs.get("socket_connect_timeout") == 3.0
        assert pool.connection_kwargs.get("socket_timeout") == 1.0
        assert pool.connection_kwargs.get("retry") is not None
        assert "retry_on_connect" not in pool.connection_kwargs

    finally:
        get_embeddings_settings.cache_clear()
        await container.close()


async def test_container_client_on_closed_port_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Container client on closed port fails fast (connect timeout), not hang."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]

    settings = EmbeddingsSettings(
        cache_redis_url=f"redis://127.0.0.1:{closed_port}/{_DB_CACHE}",
        cache_socket_connect_timeout_seconds=0.5,
        cache_socket_timeout_seconds=0.5,
        _env_file=None,
    )

    monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
    get_embeddings_settings.cache_clear()

    try:
        container = ApplicationContainer()
        client = container.embeddings_redis

        start = time.monotonic()
        try:
            await client.ping()
            pytest.fail("Expected connection error on closed port")
        except (ConnectionRefusedError, OSError, TimeoutError, RedisError):
            pass
        elapsed = time.monotonic() - start

        # Should fail fast (~connect timeout, not hang)
        assert elapsed < 2.0, f"Closed port took {elapsed:.2f}s, expected < 2s"

    finally:
        get_embeddings_settings.cache_clear()
        await container.close()


async def test_embedding_service_cache_miss_then_hit_on_live_redis(
    redis_available: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EmbeddingService cache miss on new key, then hit on second call (live Redis).

    Uses a unique key per run to ensure clean state.
    Scenario: first call is a miss (new key), second call hits the cache.
    This is NOT a timeout test - timeout scenario is covered by
    test_silent_tcp_server_returns_in_bounded_time in unit tests.
    """
    test_suffix = uuid4().hex[:8]
    unique_text = f"hello world {test_suffix}"
    settings = EmbeddingsSettings(
        cache_redis_url=_redis_uri(_DB_CACHE),
        cache_socket_connect_timeout_seconds=3.0,
        cache_socket_timeout_seconds=1.0,
        _env_file=None,
    )

    monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
    get_embeddings_settings.cache_clear()

    try:
        container = ApplicationContainer()
        client = container.embeddings_redis

        embedder = FakeEmbedder()
        metrics = RecordingMetricsCollector()

        service = EmbeddingService(
            embedder=embedder,
            redis=client,
            metrics=metrics,
            revision="test-revision",
            batch_size=32,
            ttl_seconds=3600,
        )

        # First call is a guaranteed miss: the text carries a per-run suffix.
        vectors = await service.embed([unique_text])
        assert len(vectors) == 1
        assert len(vectors[0]) == 4
        assert embedder.calls == [[unique_text]]

        # Second call should hit cache
        vectors2 = await service.embed([unique_text])
        assert vectors2 == vectors
        assert embedder.calls == [[unique_text]]  # No additional call

    finally:
        # Clean up our test keys
        test_client = aioredis.from_url(  # type: ignore[no-untyped-call]
            _redis_uri(_DB_CACHE),
            socket_connect_timeout=_PROBE_CONNECT_TIMEOUT,
            socket_timeout=1,
            retry=Retry(NoBackoff(), 0),
        )
        try:
            test_key = _make_cache_key("fake-model", "test-revision", unique_text)
            await test_client.delete(test_key)
        finally:
            await test_client.aclose()

        get_embeddings_settings.cache_clear()
        await container.close()


async def test_connection_kwargs_are_correctly_set(
    redis_available: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify the connection pool has the correct timeout and retry settings."""
    settings = EmbeddingsSettings(
        cache_redis_url=_redis_uri(_DB_CACHE),
        cache_socket_connect_timeout_seconds=2.5,
        cache_socket_timeout_seconds=0.8,
        _env_file=None,
    )

    monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
    get_embeddings_settings.cache_clear()

    try:
        container = ApplicationContainer()
        client = container.embeddings_redis

        pool = client.connection_pool
        kwargs = pool.connection_kwargs

        # Verify timeouts are set (not None, > 0)
        assert kwargs.get("socket_connect_timeout") == 2.5
        assert kwargs.get("socket_timeout") == 0.8
        assert kwargs.get("socket_connect_timeout") is not None
        assert kwargs.get("socket_timeout") is not None
        assert kwargs.get("socket_connect_timeout", 0) > 0
        assert kwargs.get("socket_timeout", 0) > 0
        # socket_timeout == 0 means no timeout in redis-py - must not be 0
        assert kwargs.get("socket_timeout", 0) != 0

        # Verify retry is set (Retry(NoBackoff(), 0) = fail fast)
        retry = kwargs.get("retry")
        assert retry is not None
        assert isinstance(retry, Retry)
        assert retry._retries == 0
        assert isinstance(retry._backoff, NoBackoff)

        # Verify retry_on_connect is NOT passed (causes TypeError in 6.4.0)
        assert "retry_on_connect" not in kwargs

    finally:
        get_embeddings_settings.cache_clear()
        await container.close()
