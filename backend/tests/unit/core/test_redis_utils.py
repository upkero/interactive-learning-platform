"""Unit tests for Redis URL sanitization (story 2.3, reviewer comment B-2)."""

import pytest
from redis.connection import parse_url as redis_parse_url

from src.app.core.settings.embeddings import EmbeddingsSettings
from src.app.core.settings.redis_utils import (
    build_embeddings_redis_url,
    create_embeddings_redis_connection_kwargs,
    create_embeddings_redis_pool,
    strip_redis_timeout_params,
)

pytestmark = pytest.mark.unit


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

    def test_plus_sign_decodes_to_space_and_is_not_a_timeout_name(self) -> None:
        """Plus sign in parameter name decodes to space per parse_qs semantics.

        ``socket+timeout`` → ``socket timeout`` (with space), which is NOT in
        _TIMEOUT_QUERY_PARAMS, so it must be preserved as-is. This matches
        redis-py's parse_qs behavior exactly.
        """
        url = "redis://localhost:6379/3?socket+timeout=inf"
        result = strip_redis_timeout_params(url)
        # The param name decodes to 'socket timeout' (not a timeout param), so it stays
        assert result == "redis://localhost:6379/3?socket+timeout=inf"

    def test_plus_sign_in_non_timeout_param_preserved(self) -> None:
        """Non-timeout param with plus in name is preserved with original encoding."""
        url = "redis://localhost:6379/3?client+name=test&socket_timeout=inf"
        result = strip_redis_timeout_params(url)
        # socket_timeout stripped, client+name preserved
        assert result == "redis://localhost:6379/3?client+name=test"

    # --- Multi-encoded timeout parameter names ---

    def test_strips_multi_encoded_socket_timeout(self) -> None:
        """%73ocket%5Ftimeout (both s and _ encoded) should be stripped."""
        url = "redis://localhost:6379/3?%73ocket%5Ftimeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_multi_encoded_socket_connect_timeout(self) -> None:
        """%73ocket%5Fconnect%5Ftimeout (multiple encoded chars) should be stripped."""
        url = "redis://localhost:6379/3?%73ocket%5Fconnect%5Ftimeout=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    def test_strips_multi_encoded_uppercase_hex(self) -> None:
        """%53OCKET%5FTIMEOUT (uppercase hex) should be stripped."""
        url = "redis://localhost:6379/3?%53OCKET%5FTIMEOUT=inf"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"

    # --- Duplicate timeout parameters (plain + encoded) ---

    def test_strips_duplicate_plain_and_encoded_timeout(self) -> None:
        """Both plain and encoded forms of same timeout param must be stripped.

        ``?socket_timeout=1&%73ocket_timeout=2`` → both removed, no query left.
        """
        url = "redis://localhost:6379/3?socket_timeout=1&%73ocket_timeout=2"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3"
        assert "?" not in result

    def test_strips_duplicate_encoded_and_plain_connect_timeout(self) -> None:
        """Duplicate socket_connect_timeout in plain and encoded forms both stripped."""
        url = "redis://localhost:6379/3?%73ocket_connect_timeout=1&socket_connect_timeout=2&db=5"
        result = strip_redis_timeout_params(url)
        assert result == "redis://localhost:6379/3?db=5"

    # --- Equivalence with redis-py's parse_qs decoding ---

    @pytest.mark.parametrize(
        "raw_name,expected_decoded",
        [
            ("socket_timeout", "socket_timeout"),
            ("socket_connect_timeout", "socket_connect_timeout"),
            ("timeout", "timeout"),
            ("socket%5Ftimeout", "socket_timeout"),
            ("socket%5ftimeout", "socket_timeout"),
            ("%73ocket_connect_timeout", "socket_connect_timeout"),
            ("%53OCKET_CONNECT_TIMEOUT", "SOCKET_CONNECT_TIMEOUT"),
            ("%74imeout", "timeout"),
            ("client%5Fname", "client_name"),
            ("socket+timeout", "socket timeout"),
            ("socket+connect+timeout", "socket connect timeout"),
            ("client+name", "client name"),
            ("%73ocket%5Ftimeout", "socket_timeout"),
            ("%73ocket%5Fconnect%5Ftimeout", "socket_connect_timeout"),
            ("%53OCKET%5FTIMEOUT", "SOCKET_TIMEOUT"),
            ("a%2Bb", "a+b"),
        ],
    )
    def test_decode_param_name_matches_parse_qs(self, raw_name: str, expected_decoded: str) -> None:
        """_decode_param_name must match urllib.parse.parse_qs key decoding exactly.

        This ensures our timeout parameter detection stays in sync with redis-py's
        URL parsing semantics. We test against parse_qs because that's what
        redis-py.ConnectionPool.parse_url uses internally.
        """
        from urllib.parse import parse_qs

        from src.app.core.settings.redis_utils import _decode_param_name

        # Get the key as parse_qs would produce it
        parsed = parse_qs(f"{raw_name}=value")
        parse_qs_key = next(iter(parsed.keys()))

        # Our decoder
        our_key = _decode_param_name(raw_name)

        # Both must match the expected decoded form
        assert parse_qs_key == expected_decoded, f"parse_qs mismatch: {parse_qs_key!r} != {expected_decoded!r}"
        assert our_key == expected_decoded, f"_decode_param_name mismatch: {our_key!r} != {expected_decoded!r}"
        assert our_key == parse_qs_key, f"Decoder diverges from parse_qs: {our_key!r} != {parse_qs_key!r}"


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
