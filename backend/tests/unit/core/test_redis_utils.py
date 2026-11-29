"""Unit tests for Redis URL sanitization (story 2.3, reviewer comment B-2)."""

from src.app.core.settings.embeddings import EmbeddingsSettings
from src.app.core.settings.redis_utils import build_embeddings_redis_url, strip_redis_timeout_params


class TestStripRedisTimeoutParams:
    """Tests for strip_redis_timeout_params function."""

    def test_strips_socket_timeout(self) -> None:
        url = "redis://localhost:6379/3?socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_socket_connect_timeout(self) -> None:
        url = "redis://localhost:6379/3?socket_connect_timeout=5.0"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_timeout_param(self) -> None:
        url = "redis://localhost:6379/3?timeout=10"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_all_timeout_params(self) -> None:
        url = "redis://localhost:6379/3?socket_timeout=inf&socket_connect_timeout=5&timeout=10"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_preserves_db_in_path(self) -> None:
        url = "redis://localhost:6379/5?socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/5"

    def test_preserves_db_query_param(self) -> None:
        url = "redis://localhost:6379?db=3&socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379?db=3"

    def test_preserves_other_query_params(self) -> None:
        url = "redis://localhost:6379/3?socket_timeout=inf&max_connections=50&ssl=true"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3?max_connections=50&ssl=true"

    def test_preserves_auth_credentials(self) -> None:
        url = "redis://user:pass@localhost:6379/3?socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://user:pass@localhost:6379/3"

    def test_preserves_rediss_scheme(self) -> None:
        url = "rediss://localhost:6379/3?socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "rediss://localhost:6379/3"

    def test_preserves_unix_socket(self) -> None:
        url = "unix:///tmp/redis.sock?db=3&socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        # urlunsplit normalizes unix:/// to unix:/ (single slash after scheme)
        assert result == "unix:/tmp/redis.sock?db=3"

    def test_case_insensitive_param_names(self) -> None:
        url = "redis://localhost:6379/3?SOCKET_TIMEOUT=inf&Socket_Connect_Timeout=5"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_no_timeout_params_unchanged(self) -> None:
        url = "redis://localhost:6379/3?max_connections=50"
        result = strip_redis_timeout_params(url)
        assert result == url

    def test_empty_url_unchanged(self) -> None:
        url = "redis://localhost:6379/3"
        result = strip_redis_timeout_params(url)
        assert result == url


class TestBuildEmbeddingsRedisUrl:
    """Tests for build_embeddings_redis_url convenience function."""

    def test_builds_from_settings(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?socket_timeout=inf",
            _env_file=None,
        )
        result = build_embeddings_redis_url(settings)
        assert result == "redis://localhost:6379/3"

    def test_preserves_other_params(self) -> None:
        settings = EmbeddingsSettings(
            cache_redis_url="redis://localhost:6379/3?socket_timeout=inf&max_connections=100",
            _env_file=None,
        )
        result = build_embeddings_redis_url(settings)
        assert result == "redis://localhost:6379/3?max_connections=100"
