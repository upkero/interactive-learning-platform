"""Unit tests for Redis URL sanitization (story 2.3, reviewer comment B-2)."""

import pytest

from src.app.core.settings.embeddings import EmbeddingsSettings
from src.app.core.settings.redis_utils import (
    create_embeddings_redis_connection_kwargs,
    create_embeddings_redis_pool,
)

pytestmark = pytest.mark.unit


class TestCreateEmbeddingsRedisConnectionKwargs:
    """Tests for create_embeddings_redis_connection_kwargs (redis-py-aware parser)."""

    def test_parses_basic_redis_url(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert kwargs["host"] == "localhost"
        assert kwargs["port"] == 6379
        assert kwargs["db"] == 3

    def test_parses_redis_url_with_db_query_param(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379?db=5",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert kwargs["host"] == "localhost"
        assert kwargs["port"] == 6379
        assert kwargs["db"] == 5

    def test_strips_socket_timeout_from_parsed_options(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?socket_timeout=inf",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "socket_timeout" not in kwargs
        assert kwargs["db"] == 3

    def test_strips_socket_connect_timeout_from_parsed_options(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?socket_connect_timeout=10",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "socket_connect_timeout" not in kwargs
        assert kwargs["db"] == 3

    def test_strips_timeout_from_parsed_options(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?timeout=5",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "timeout" not in kwargs
        assert kwargs["db"] == 3

    def test_strips_retry_on_timeout_from_parsed_options(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?retry_on_timeout=true",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "retry_on_timeout" not in kwargs
        assert kwargs["db"] == 3

    def test_strips_retry_on_error_from_parsed_options(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?retry_on_error=ConnectionError",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "retry_on_error" not in kwargs
        assert kwargs["db"] == 3

    def test_preserves_other_parsed_options(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?max_connections=50&socket_keepalive=true&health_check_interval=30",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert kwargs["max_connections"] == 50
        assert kwargs["socket_keepalive"] is True
        assert kwargs["health_check_interval"] == 30
        assert kwargs["db"] == 3

    def test_preserves_auth_credentials(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://user:pass@localhost:6379/3",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert kwargs["username"] == "user"
        assert kwargs["password"] == "pass"
        assert kwargs["db"] == 3

    def test_preserves_rediss_scheme_ssl_connection_class(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="rediss://localhost:6379/3",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "connection_class" in kwargs
        assert kwargs["connection_class"].__name__ == "SSLConnection"
        assert kwargs["db"] == 3

    def test_preserves_unix_socket(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="unix:///tmp/redis.sock?db=3",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert kwargs["path"] == "/tmp/redis.sock"
        assert "connection_class" in kwargs
        assert kwargs["connection_class"].__name__ == "UnixDomainSocketConnection"
        assert kwargs["db"] == 3

    def test_preserves_unix_socket_with_credentials(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="unix://user@/tmp/redis.sock?db=0",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert kwargs["path"] == "/tmp/redis.sock"
        assert kwargs["username"] == "user"
        assert kwargs["db"] == 0

    def test_strips_percent_encoded_socket_timeout(self) -> None:
        """socket%5Ftimeout (percent-encoded _) should be stripped by redis-py parser."""
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?socket%5Ftimeout=inf",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "socket_timeout" not in kwargs
        assert kwargs["db"] == 3

    def test_strips_percent_encoded_socket_connect_timeout(self) -> None:
        """%73ocket_connect_timeout (percent-encoded s) should be stripped, db preserved."""
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379?%73ocket_connect_timeout=inf&db=5",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "socket_connect_timeout" not in kwargs
        assert kwargs["db"] == 5

    def test_rejects_double_question_mark_url(self) -> None:
        """URL with double '?' must be rejected with clear error."""
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3??socket_timeout=inf",
            _env_file=None,
        )
        with pytest.raises(ValueError, match="malformed parameter name"):
            create_embeddings_redis_connection_kwargs(settings)

    def test_leading_ampersand_is_handled_by_redis_parser(self) -> None:
        """Leading '&' in query is handled by redis-py parser (not malformed)."""
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?&socket_timeout=inf",
            _env_file=None,
        )
        # Should not raise; redis-py parser handles leading & correctly
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "socket_timeout" not in kwargs
        assert kwargs["db"] == 3

    def test_case_insensitive_stripping_via_redis_parser(self) -> None:
        """redis-py parser lowercases parameter names; SOCKET_TIMEOUT becomes socket_timeout."""
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?SOCKET_TIMEOUT=inf",
            _env_file=None,
        )
        kwargs = create_embeddings_redis_connection_kwargs(settings)
        assert "socket_timeout" not in kwargs
        assert kwargs["db"] == 3


class TestCreateEmbeddingsRedisPool:
    """Tests for create_embeddings_redis_pool (full pool creation)."""

    def test_creates_pool_with_explicit_timeouts_and_retry(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?socket_timeout=inf&socket_connect_timeout=inf",
            cache_socket_timeout_seconds=0.5,
            cache_socket_connect_timeout_seconds=0.25,
            _env_file=None,
        )
        pool = create_embeddings_redis_pool(settings)
        # Verify the pool has the explicit timeouts from settings, NOT from URL
        assert pool.connection_kwargs["socket_timeout"] == 0.5
        assert pool.connection_kwargs["socket_connect_timeout"] == 0.25
        # Verify retry policy is Retry(NoBackoff(), 0)
        from redis.asyncio.retry import Retry
        from redis.backoff import NoBackoff

        retry = pool.connection_kwargs.get("retry")
        assert retry is not None
        assert isinstance(retry, Retry)
        assert retry._retries == 0
        assert isinstance(retry._backoff, NoBackoff)
        # Verify URL params (db, etc.) are preserved
        assert pool.connection_kwargs["db"] == 3

    def test_pool_preserves_max_connections_from_url(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?max_connections=100",
            cache_socket_timeout_seconds=1.0,
            cache_socket_connect_timeout_seconds=3.0,
            _env_file=None,
        )
        pool = create_embeddings_redis_pool(settings)
        # max_connections is a pool attribute, not in connection_kwargs
        assert pool.max_connections == 100
        assert pool.connection_kwargs["socket_timeout"] == 1.0
        assert pool.connection_kwargs["socket_connect_timeout"] == 3.0

    def test_pool_with_unix_socket(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="unix:///tmp/redis.sock?db=2",
            cache_socket_timeout_seconds=1.0,
            cache_socket_connect_timeout_seconds=3.0,
            _env_file=None,
        )
        pool = create_embeddings_redis_pool(settings)
        assert pool.connection_kwargs["path"] == "/tmp/redis.sock"
        assert pool.connection_kwargs["db"] == 2
        assert pool.connection_kwargs["socket_timeout"] == 1.0
        assert pool.connection_kwargs["socket_connect_timeout"] == 3.0
        # connection_class is a pool attribute, not in connection_kwargs
        assert pool.connection_class.__name__ == "UnixDomainSocketConnection"

    def test_pool_with_rediss_scheme(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="rediss://localhost:6379/3",
            cache_socket_timeout_seconds=1.0,
            cache_socket_connect_timeout_seconds=3.0,
            _env_file=None,
        )
        pool = create_embeddings_redis_pool(settings)
        assert pool.connection_kwargs["db"] == 3
        # connection_class is a pool attribute, not in connection_kwargs
        assert pool.connection_class.__name__ == "SSLConnection"
        assert pool.connection_kwargs["socket_timeout"] == 1.0
        assert pool.connection_kwargs["socket_connect_timeout"] == 3.0
