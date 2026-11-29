"""Unit tests for embedding cache Redis timeouts (story 2.3, reviewer comment B-2).

Key scenario: TCP server accepts connection and NEVER replies (silent server).
The client MUST return in bounded time, not hang.
"""

import asyncio
import contextlib
import socket
import threading
import time
from collections.abc import Sequence

import pytest
from redis.exceptions import RedisError

from src.app.bootstrap import container as container_module
from src.app.bootstrap.container import ApplicationContainer
from src.app.core.settings.embeddings import EmbeddingsSettings, get_embeddings_settings
from src.app.embeddings.base import Embedder
from src.app.services.solver.search.embedding_service import EmbeddingService
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector

pytestmark = pytest.mark.unit

# Logical database index used in the local fake-server URLs below. Those servers
# are plain sockets, so the index is never resolved by a real Redis instance;
# it is kept distinct from the production cache database (/3) on purpose.
_FAKE_SERVER_DB = 8

# Hard deadline for a single embedding call. It is enforced twice: asyncio
# cancels the call and fails THIS test with a readable message, and the
# pytest-timeout marker aborts the test if the cancellation itself hangs.
# A timeout leak in the Redis client can therefore never hang CI forever.
_EMBED_DEADLINE_SECONDS = 5.0


class FakeEmbedder(Embedder):
    """Deterministic vector per text; records every model call."""

    model_name = "fake-model"
    dimension = 4

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[float(i) for i in range(self.dimension)] for _ in texts]


class SilentTCPServer:
    """TCP server that accepts connections and NEVER replies.

    Runs in a background thread to avoid asyncio.start_server hang on wait_closed().
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self.port = port
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._accepted_sockets: list[socket.socket] = []

    def start(self) -> int:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind((self.host, self.port))
        self._socket.listen(5)
        self.port = self._socket.getsockname()[1]
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        # Wait for server to be ready
        time.sleep(0.1)
        return self.port

    def _run(self) -> None:
        assert self._socket is not None
        self._socket.settimeout(1.0)  # Allow checking _running flag
        while self._running:
            try:
                conn, _ = self._socket.accept()
                self._accepted_sockets.append(conn)
                # NEVER reply - just hold the connection open
            except TimeoutError:
                continue
            except OSError:
                break

    def stop(self) -> None:
        self._running = False
        if self._socket:
            self._socket.close()
        for conn in self._accepted_sockets:
            with contextlib.suppress(OSError):
                conn.close()
        if self._thread:
            self._thread.join(timeout=1.0)


async def test_silent_tcp_server_returns_in_bounded_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TCP server accepts connection but NEVER replies -> client returns in ~read_timeout.

    This is the KEY test for reviewer comment B-2: a server that accepts TCP
    and then goes silent must not hang the client indefinitely.

    Uses a real Redis client from the container (DI) against a silent TCP server.
    """
    server = SilentTCPServer()
    port = server.start()

    try:
        # Create settings with short timeouts pointing to the silent server
        settings = EmbeddingsSettings(
            cache_redis_url=f"redis://127.0.0.1:{port}/{_FAKE_SERVER_DB}",
            cache_socket_connect_timeout_seconds=0.5,
            cache_socket_timeout_seconds=0.5,
            _env_file=None,
        )

        # Get the REAL client from container by patching settings getter in container module
        monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
        get_embeddings_settings.cache_clear()

        try:
            container = ApplicationContainer()
            client = container.embeddings_redis

            # Verify the client has the expected timeouts configured
            pool = client.connection_pool
            assert pool.connection_kwargs.get("socket_connect_timeout") == 0.5
            assert pool.connection_kwargs.get("socket_timeout") == 0.5
            assert pool.connection_kwargs.get("retry") is not None
            assert "retry_on_connect" not in pool.connection_kwargs

            # Build EmbeddingService with this client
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

            # Call embed - should return in bounded time (~1s for read timeout)
            start = time.monotonic()
            vectors = await service.embed(["test text"])
            elapsed = time.monotonic() - start

            # Should return within ~3s (connect timeout 0.5 + read timeout 0.5 + overhead)
            # The key assertion: it DOES return (not hang), and read timeout fires
            assert elapsed < 3.0, f"Call took {elapsed:.2f}s, expected < 3s (read timeout should fire)"
            assert len(vectors) == 1
            assert len(vectors[0]) == 4
            # Embedder was called because cache miss (timeout -> miss)
            assert embedder.calls == [["test text"]]

        finally:
            get_embeddings_settings.cache_clear()
            await container.close()

    finally:
        server.stop()


async def test_closed_port_returns_in_bounded_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Closed port (connection refused) -> client returns quickly with cache miss.

    Regression test: ensure connection errors are also handled as cache misses.
    """
    # Use a port that's definitely closed
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]

    settings = EmbeddingsSettings(
        cache_redis_url=f"redis://127.0.0.1:{closed_port}/{_FAKE_SERVER_DB}",
        cache_socket_connect_timeout_seconds=0.5,
        cache_socket_timeout_seconds=0.5,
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

        start = time.monotonic()
        vectors = await service.embed(["test text"])
        elapsed = time.monotonic() - start

        # Should return quickly (connection refused is fast)
        assert elapsed < 2.0, f"Call took {elapsed:.2f}s"
        assert len(vectors) == 1
        assert embedder.calls == [["test text"]]

    finally:
        get_embeddings_settings.cache_clear()
        await container.close()


async def test_closed_port_with_container_client_fails_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Container client on closed port fails fast (connect timeout), not hang."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]

    settings = EmbeddingsSettings(
        cache_redis_url=f"redis://127.0.0.1:{closed_port}/{_FAKE_SERVER_DB}",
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


async def _create_container_with_settings(
    settings: EmbeddingsSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> ApplicationContainer:
    """Helper to create container with patched settings."""
    monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
    get_embeddings_settings.cache_clear()
    return ApplicationContainer()


async def test_url_timeout_params_do_not_override_configured_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """URL timeout parameters must NOT override explicitly configured timeouts.

    This is the CORE regression test for reviewer comment B-2: a URL like
    redis://host:port/3?socket_timeout=inf must NOT cause the client to have
    infinite timeouts. The configured finite timeouts from EmbeddingsSettings
    must be the effective ones.
    """
    # Use a closed port so we can detect if infinite timeout is used (would hang)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]

    # URL contains socket_timeout=inf, but settings specify 0.25s
    settings = EmbeddingsSettings(
        cache_redis_url=f"redis://127.0.0.1:{closed_port}/{_FAKE_SERVER_DB}?socket_timeout=inf&socket_connect_timeout=inf",
        cache_socket_connect_timeout_seconds=0.25,
        cache_socket_timeout_seconds=0.25,
        _env_file=None,
    )

    container = await _create_container_with_settings(settings, monkeypatch)
    client = container.embeddings_redis

    # CRITICAL: Verify effective timeouts are the configured finite values, NOT inf
    pool = client.connection_pool
    assert pool.connection_kwargs.get("socket_connect_timeout") == 0.25, (
        f"socket_connect_timeout should be 0.25 (configured), "
        f"got {pool.connection_kwargs.get('socket_connect_timeout')}"
    )
    assert pool.connection_kwargs.get("socket_timeout") == 0.25, (
        f"socket_timeout should be 0.25 (configured), got {pool.connection_kwargs.get('socket_timeout')}"
    )
    # URL's timeout=inf should also be stripped (not a valid kwarg anyway)
    assert "timeout" not in pool.connection_kwargs

    # Verify it actually fails fast (doesn't hang with inf timeout)
    start = time.monotonic()
    try:
        await client.ping()
        pytest.fail("Expected connection error on closed port")
    except (ConnectionRefusedError, OSError, TimeoutError, RedisError):
        pass
    elapsed = time.monotonic() - start

    # With 0.25s connect timeout, should fail in ~0.25-1s, not hang for 10s+
    assert elapsed < 2.0, f"Should fail fast with 0.25s timeout, took {elapsed:.2f}s"

    get_embeddings_settings.cache_clear()
    await container.close()


async def test_embedding_service_returns_vector_on_silent_server_with_url_timeout_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full end-to-end test: silent server + URL timeout override -> returns vector.

    This tests the complete flow: ApplicationContainer -> EmbeddingService -> embed()
    with a URL containing ?socket_timeout=inf. The call must return a vector
    (cache miss -> embedder called) in bounded time, proving the URL override
    was neutralized and the configured finite timeout is effective.
    """
    server = SilentTCPServer()
    port = server.start()

    try:
        # URL has inf timeouts, but settings have finite 0.25s timeouts
        settings = EmbeddingsSettings(
            cache_redis_url=f"redis://127.0.0.1:{port}/{_FAKE_SERVER_DB}?socket_timeout=inf&socket_connect_timeout=inf",
            cache_socket_connect_timeout_seconds=0.25,
            cache_socket_timeout_seconds=0.25,
            _env_file=None,
        )

        container = await _create_container_with_settings(settings, monkeypatch)
        client = container.embeddings_redis

        # Verify effective timeouts are finite
        pool = client.connection_pool
        assert pool.connection_kwargs.get("socket_connect_timeout") == 0.25
        assert pool.connection_kwargs.get("socket_timeout") == 0.25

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

        # Call embed - must return in bounded time (~0.5-1s), NOT hang
        start = time.monotonic()
        vectors = await service.embed(["test text"])
        elapsed = time.monotonic() - start

        # Should return within ~3s (0.25+0.25+overhead), not hang indefinitely
        assert elapsed < 3.0, f"Call took {elapsed:.2f}s, expected < 3s (finite timeout should fire)"
        assert len(vectors) == 1
        assert len(vectors[0]) == 4
        # Embedder was called (cache miss due to timeout)
        assert embedder.calls == [["test text"]]

    finally:
        get_embeddings_settings.cache_clear()
        await container.close()
        server.stop()


@pytest.mark.timeout(30)
async def test_container_embedding_service_returns_vector_on_silent_server_with_url_timeout_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Container-level regression test for reviewer comment B-2 (round 4).

    The URL carries conflicting timeout values, the settings carry finite ones.
    The service taken from ``ApplicationContainer.embedding_service`` must call
    the model and return a vector before the test deadline expires. If the
    timeout leak returns, the deadline interrupts this test itself instead of
    letting it hang.
    """
    server = SilentTCPServer()
    port = server.start()

    try:
        settings = EmbeddingsSettings(
            cache_redis_url=f"redis://127.0.0.1:{port}/{_FAKE_SERVER_DB}?socket_timeout=inf&socket_connect_timeout=inf",
            cache_socket_connect_timeout_seconds=0.25,
            cache_socket_timeout_seconds=0.25,
            _env_file=None,
        )

        monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
        monkeypatch.setattr(
            container_module,
            "PrometheusMetricsCollector",
            lambda: RecordingMetricsCollector(),
        )
        get_embeddings_settings.cache_clear()

        embedder = FakeEmbedder()
        monkeypatch.setattr(container_module, "LazyEmbedder", lambda *args, **kwargs: embedder)

        container = ApplicationContainer()
        try:
            service = container.embedding_service

            # The configured finite timeouts must be the effective ones.
            pool = container.embeddings_redis.connection_pool
            assert pool.connection_kwargs.get("socket_connect_timeout") == 0.25
            assert pool.connection_kwargs.get("socket_timeout") == 0.25

            start = time.monotonic()
            try:
                vectors = await asyncio.wait_for(
                    service.embed(["test text"]),
                    timeout=_EMBED_DEADLINE_SECONDS,
                )
            except TimeoutError:
                pytest.fail(
                    f"embedding call exceeded the {_EMBED_DEADLINE_SECONDS}s test deadline: "
                    "the Redis timeout leak is back"
                )
            elapsed = time.monotonic() - start

            assert elapsed < 3.0, f"Call took {elapsed:.2f}s, expected < 3s (finite timeout should fire)"
            assert len(vectors) == 1
            assert len(vectors[0]) == 4
            # The model was called: the cache miss fell through to the embedder.
            assert embedder.calls == [["test text"]]
        finally:
            get_embeddings_settings.cache_clear()
            await container.close()
    finally:
        server.stop()


@pytest.mark.timeout(30)
async def test_container_rejects_malformed_double_question_mark_redis_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A double-'?' URL must never reach redis-py with a leaked timeout.

    ``redis://host:6379/3??socket_timeout=inf`` used to slip past the string
    filter and give the client an infinite timeout. The URL is now rejected
    while the client is being built, with a message that names the problem.
    """
    settings = EmbeddingsSettings(
        cache_redis_url=f"redis://127.0.0.1:6379/{_FAKE_SERVER_DB}??socket_timeout=inf",
        _env_file=None,
    )

    monkeypatch.setattr(container_module, "get_embeddings_settings", lambda: settings)
    get_embeddings_settings.cache_clear()

    container = ApplicationContainer()
    try:
        with pytest.raises(ValueError, match="malformed parameter name"):
            _ = container.embeddings_redis
    finally:
        get_embeddings_settings.cache_clear()
        await container.close()
