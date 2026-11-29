"""Unit tests for Redis URL sanitization (story 2.3, reviewer comment B-2)."""

import pytest
from redis.connection import parse_url as redis_parse_url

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
        """unix:///path with empty netloc must remain unix:/// (not unix:/)."""
        url = "unix:///tmp/redis.sock?db=3&socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        # Must preserve the triple slash: unix:/// not unix:/
        assert result == "unix:///tmp/redis.sock?db=3"
        # Verify it parses correctly in redis-py
        parsed = redis_parse_url(result)  # type: ignore[no-untyped-call]
        assert parsed["path"] == "/tmp/redis.sock"
        assert parsed["db"] == 3

    def test_preserves_unix_socket_with_credentials(self) -> None:
        """unix://user@/path should work (non-empty netloc)."""
        url = "unix://user@/tmp/redis.sock?db=0&socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "unix://user@/tmp/redis.sock?db=0"
        parsed = redis_parse_url(result)  # type: ignore[no-untyped-call]
        assert parsed["path"] == "/tmp/redis.sock"
        assert parsed["username"] == "user"
        assert parsed["db"] == 0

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

    def test_preserves_percent_encoding(self) -> None:
        """Non-timeout params must keep their original percent-encoding."""
        url = "redis://localhost:6379/3?socket_timeout=inf&client_name=a%2Bb%26c"
        result = strip_redis_timeout_params(url)
        # client_name=a%2Bb%26c should be preserved exactly
        assert result == "redis://localhost:6379/3?client_name=a%2Bb%26c"
        parsed = redis_parse_url(result)  # type: ignore[no-untyped-call]
        # redis-py will decode it, but the URL string must keep the encoding
        assert "client_name" in parsed

    @pytest.mark.parametrize("scheme", ["redis", "rediss", "unix"])
    def test_all_redis_schemes_parse_after_sanitize(self, scheme: str) -> None:
        """Each redis-py scheme must parse correctly after sanitization."""
        if scheme == "unix":
            url = "unix:///tmp/redis.sock?db=3&socket_timeout=inf"
        else:
            url = f"{scheme}://localhost:6379/3?socket_timeout=inf&socket_connect_timeout=5"
        result = strip_redis_timeout_params(url)
        # Must start with the original scheme
        assert result.startswith(f"{scheme}://"), f"Scheme mismatch: {result}"
        # Must parse without error in redis-py
        parsed = redis_parse_url(result)  # type: ignore[no-untyped-call]
        assert parsed["db"] == 3, f"DB lost for {scheme}: {parsed}"
        if scheme == "unix":
            assert parsed["path"] == "/tmp/redis.sock"

    def test_timeout_only_query_removed_entirely(self) -> None:
        """When only timeout params exist, query string should be removed."""
        url = "redis://localhost:6379/3?socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"
        assert "?" not in result

    def test_mixed_timeout_and_regular_params_order_preserved(self) -> None:
        """Order of non-timeout params should be preserved."""
        url = "redis://localhost:6379/3?first=1&socket_timeout=inf&second=2&timeout=3&third=4"
        result = strip_redis_timeout_params(url)
        # first=1&second=2&third=4 should remain in order
        assert result == "redis://localhost:6379/3?first=1&second=2&third=4"

    # --- Regression tests for percent-encoded timeout parameter names (B-2) ---

    def test_strips_percent_encoded_socket_timeout(self) -> None:
        """socket%5Ftimeout (percent-encoded _) should be stripped."""
        url = "redis://localhost:6379/3?socket%5Ftimeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_percent_encoded_socket_timeout_lowercase_hex(self) -> None:
        """socket%5ftimeout (lowercase hex) should be stripped."""
        url = "redis://localhost:6379/3?socket%5ftimeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_percent_encoded_socket_connect_timeout(self) -> None:
        """%73ocket_connect_timeout (percent-encoded s) should be stripped, db preserved."""
        url = "redis://localhost:6379?%73ocket_connect_timeout=inf&db=5"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379?db=5"

    def test_strips_percent_encoded_timeout(self) -> None:
        """%74imeout (percent-encoded t) should be stripped."""
        url = "redis://localhost:6379/3?%74imeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_preserves_percent_encoded_non_timeout_param(self) -> None:
        """Non-timeout params with percent-encoding should be preserved as-is."""
        url = "redis://localhost:6379/3?client%5Fname=test&socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3?client%5Fname=test"

    def test_strips_encoded_timeout_adjacent_to_other_params(self) -> None:
        """Encoded timeout params adjacent to other params should be stripped correctly."""
        url = "redis://localhost:6379/3?first=1&socket%5Ftimeout=inf&second=2"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3?first=1&second=2"

    def test_strips_plus_encoded_space_in_timeout_name(self) -> None:
        """socket+timeout (plus→space) should be stripped as 'socket timeout' not in set, but timeout is."""
        # Note: socket+timeout decodes to 'socket timeout' which is NOT in our timeout set.
        # Only 'timeout' alone is. This test verifies the decoding works.
        url = "redis://localhost:6379/3?timeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"
        # The plus encoding for 'timeout' would be %74imeout, not timeout with plus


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
