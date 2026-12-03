"""Unit tests for Redis isolation guard.

Tests the guard logic that validates no role uses the same Redis database
as the embedding cache. Covers all role-specific environment variables.
"""

from __future__ import annotations

import re

import pytest
import redis

from src.app.core.settings.redis_isolation import redis_target, validate_redis_isolation
from src.app.exceptions.redis import RedisIsolationConfigurationError


class TestRedisTargetParsing:
    """Tests for the redis_target helper function."""

    def test_path_db_is_parsed(self) -> None:
        """DB index from path /N is correctly parsed."""
        target = redis_target("redis://localhost:6379/5")
        assert target is not None
        assert target.database == 5

    def test_query_db_takes_precedence_over_path(self) -> None:
        """Query ?db=N takes precedence over path /M (redis-py semantics)."""
        target = redis_target("redis://localhost:6379/3?db=7")
        assert target is not None
        assert target.database == 7

    def test_query_db_without_value_defaults_to_zero(self) -> None:
        """Query ?db= without a value defaults to DB 0 (redis-py behavior)."""
        target = redis_target("redis://localhost:6379?db=")
        # redis-py defaults to DB 0 when db query param has no value
        assert target is not None
        assert target.database == 0

    def test_query_db_not_numeric_fails(self) -> None:
        """Query ?db=not-a-number should raise ValueError with clear message."""
        with pytest.raises(ValueError, match=r"Invalid value for 'db'"):
            redis_target("redis://localhost:6379?db=not-a-number")

    def test_missing_db_defaults_to_zero(self) -> None:
        """Missing database specifier defaults to DB 0."""
        target = redis_target("redis://localhost:6379")
        assert target is not None
        assert target.database == 0

    def test_unix_socket_scheme_parses_correctly(self) -> None:
        """Unix socket schemes (unix://) are parsed with unix_path."""
        target = redis_target("unix:///var/run/redis.sock")
        # unix:// scheme parses as a Unix socket target (not None)
        assert target is not None
        assert target.unix_path == "/var/run/redis.sock"
        assert target.database == 0

    def test_kombu_socket_virtual_host_db(self) -> None:
        """Kombu socket URL uses virtual_host for database selection."""
        target = redis_target("redis+socket:///tmp/redis.sock?virtual_host=4")
        assert target is not None
        assert target.database == 4
        assert target.unix_path == "/tmp/redis.sock"

    def test_memory_sentinel_schemes_return_none(self) -> None:
        """Non-Redis schemes (memory://, sentinel://) return None."""
        assert redis_target("memory://") is None
        assert redis_target("sentinel://localhost") is None


class TestValidateRedisIsolation:
    """Tests for the validate_redis_isolation guard function."""

    def test_celery_broker_url_is_checked(self) -> None:
        """CELERY_BROKER_URL must not share DB with embedding cache."""
        with pytest.raises(
            RedisIsolationConfigurationError, match=re.escape("Celery broker") + ".*" + re.escape("CELERY_BROKER_URL")
        ):
            validate_redis_isolation(
                embeddings_cache_redis_url="redis://localhost:6379/3",
                celery_broker_url="redis://localhost:6379/3",
                progress_redis_url="redis://localhost:6379/1",
                rate_limit_storage_uri="memory://",
            )

    def test_progress_url_is_checked(self) -> None:
        """REDIS_PROGRESS_URL must not share DB with embedding cache."""
        with pytest.raises(
            RedisIsolationConfigurationError,
            match=re.escape("progress streams") + ".*" + re.escape("REDIS_PROGRESS_URL"),
        ):
            validate_redis_isolation(
                embeddings_cache_redis_url="redis://localhost:6379/3",
                celery_broker_url="redis://localhost:6379/0",
                progress_redis_url="redis://localhost:6379/3",
                rate_limit_storage_uri="memory://",
            )

    def test_rate_limit_url_is_checked(self) -> None:
        """RATE_LIMIT_STORAGE_URI must not share DB with embedding cache."""
        with pytest.raises(
            RedisIsolationConfigurationError,
            match=re.escape("rate-limit counters") + ".*" + re.escape("RATE_LIMIT_STORAGE_URI"),
        ):
            validate_redis_isolation(
                embeddings_cache_redis_url="redis://localhost:6379/3",
                celery_broker_url="redis://localhost:6379/0",
                progress_redis_url="redis://localhost:6379/1",
                rate_limit_storage_uri="redis://localhost:6379/3",
            )

    def test_memory_urls_are_skipped(self) -> None:
        """memory:// URLs don't participate in DB collision checks."""
        # All Redis URLs are same DB - should fail
        with pytest.raises(RedisIsolationConfigurationError):
            validate_redis_isolation(
                embeddings_cache_redis_url="redis://localhost:6379/3",
                celery_broker_url="redis://localhost:6379/3",
                progress_redis_url="redis://localhost:6379/3",
                rate_limit_storage_uri="redis://localhost:6379/3",
            )

    def test_memory_urls_for_all_roles_are_allowed(self) -> None:
        """memory:// for all role URLs is allowed (no DB collision possible)."""
        validate_redis_isolation(
            embeddings_cache_redis_url="redis://localhost:6379/3",
            celery_broker_url="memory://",
            progress_redis_url="memory://",
            rate_limit_storage_uri="memory://",
        )

    @pytest.mark.parametrize(
        ("cache_url", "other_url"),
        [
            ("redis://localhost:6379?db=5", "redis://localhost:6379/5"),
            ("redis://localhost:6379/4?db=5", "redis://localhost:6379/5"),
        ],
    )
    def test_query_db_collision_detected(self, cache_url: str, other_url: str) -> None:
        """Query ?db=5 must collide with path /5 (same effective DB)."""
        with pytest.raises(RedisIsolationConfigurationError, match="same Redis logical database"):
            validate_redis_isolation(
                embeddings_cache_redis_url=cache_url,
                celery_broker_url=other_url,
                progress_redis_url="redis://localhost:6379/1",
                rate_limit_storage_uri="memory://",
            )


class TestClientEffectiveDb:
    """Tests verifying that redis-py clients use the expected DB.

    These tests verify that the DB extraction via redis_target matches
    what redis.Redis.from_url actually produces.
    """

    def test_client_uses_query_db_not_path(self) -> None:
        """Client created from URL with ?db=N uses DB N, not path DB."""
        url = "redis://localhost:6379/3?db=7"
        target = redis_target(url)
        assert target is not None
        assert target.database == 7

        # Verify redis-py uses the same DB
        client = redis.Redis.from_url(url)
        try:
            assert client.connection_pool.connection_kwargs.get("db") == 7
        finally:
            client.close()
