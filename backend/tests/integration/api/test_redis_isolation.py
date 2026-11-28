"""Redis logical databases isolate rate limits from the embedding cache.

Test uses dedicated Redis databases for complete isolation:
- DB 4 (cache): embedding cache
- DB 5 (broker): Celery broker
- DB 6 (progress): progress streams
- DB 7 (rate-limit): rate limits

These DBs are allocated specifically for this test and do not overlap with
CI environment (redis://localhost:6379/0, 13, 14, 15) or production
compose.yml configuration (broker 0, progress 1, rate-limit 2, cache 3).

This test verifies isolation using key-based checks instead of FLUSHDB.
For each role pair (cache↔broker, cache↔progress, cache↔rate-limit):
1. Write a unique test key in cache DB
2. Write a unique test key in role DB
3. Verify each key is visible in its own DB and not in the other
4. Clean up by deleting only the test keys

This ensures the test cannot accidentally destroy data in CI/production
Redis instances that share the same server.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from src.app.core.settings.redis_isolation import redis_target

pytestmark = pytest.mark.integration

# Redis URL with default host/port, DBs allocated specifically for this test
ILP_TEST_REDIS_URL = os.environ.get("ILP_TEST_REDIS_URL", "redis://localhost:6379")

# Dedicated DB indices for complete isolation
_DB_CACHE = int(os.environ.get("ILP_TEST_DB_CACHE", "4"))
_DB_BROKER = int(os.environ.get("ILP_TEST_DB_BROKER", "5"))
_DB_PROGRESS = int(os.environ.get("ILP_TEST_DB_PROGRESS", "6"))
_DB_RATE_LIMIT = int(os.environ.get("ILP_TEST_DB_RATE_LIMIT", "7"))

# CI/Production env vars to check for DB conflicts (all 7 role variables)
_ENV_DB_VARS = [
    "CELERY_BROKER_URL",
    "REDIS_PROGRESS_URL",
    "RATE_LIMIT_STORAGE_URI",
    "EMBEDDINGS_CACHE_REDIS_URL",
    "REDIS_URL",
    "TEST_CELERY_BROKER_URL",
    "TEST_CELERY_REDIS_URL",
]

# Redis schemes that use logical databases
_REDIS_SCHEMES = {"redis", "rediss"}


def _client(uri: str) -> Redis:
    return Redis.from_url(uri, socket_connect_timeout=1, socket_timeout=1, retry=Retry(NoBackoff(), 0))


def _scheme(uri: str) -> str:
    """Extract scheme from URL (e.g., 'redis' from 'redis://...')."""
    return urlsplit(uri).scheme


def _parse_db_from_env(var_name: str) -> int | None:
    """Extract DB index from environment variable URL, or None if variable not set or non-Redis scheme.

    For non-Redis schemes (memory://, sentinel://, etc.), returns None since
    these roles don't use Redis logical databases.
    """
    value = os.environ.get(var_name)
    if not value:
        return None

    target = redis_target(value)
    return target.database if target else None


def _check_url_validation() -> None:
    """Verify that ILP_TEST_REDIS_URL does not contain any query parameters."""
    scheme = _scheme(ILP_TEST_REDIS_URL)
    if scheme not in _REDIS_SCHEMES:
        return  # Non-Redis scheme, skip validation

    # Check path for DB number
    path = urlsplit(ILP_TEST_REDIS_URL).path.strip("/")
    if path:
        pytest.fail(
            f"ILP_TEST_REDIS_URL must not contain a DB number in path: {ILP_TEST_REDIS_URL}. "
            f"Use host:port only; DBs are assigned via ILP_TEST_DB_* environment variables."
        )

    # Check query string - any query parameter is not allowed
    query = urlsplit(ILP_TEST_REDIS_URL).query
    if query:
        pytest.fail(
            f"ILP_TEST_REDIS_URL must not contain query parameters: {ILP_TEST_REDIS_URL}. "
            f"Use host:port only; DBs are assigned via ILP_TEST_DB_* environment variables. "
            f"Example: redis://localhost:6379"
        )


def _check_db_isolation() -> None:
    """Verify that test DBs don't conflict with any configured Redis DBs."""
    test_dbs = {_DB_CACHE, _DB_BROKER, _DB_PROGRESS, _DB_RATE_LIMIT}
    env_dbs: set[int] = set()

    for var_name in _ENV_DB_VARS:
        db = _parse_db_from_env(var_name)
        if db is not None:
            env_dbs.add(db)

    conflicts = test_dbs & env_dbs
    if conflicts:
        conflicting_vars = [var for var in _ENV_DB_VARS if _parse_db_from_env(var) in conflicts]
        pytest.fail(
            f"Test Redis DB indices {sorted(conflicts)} conflict with environment variables: "
            f"{conflicting_vars}. These test DBs must not overlap with CI/production DBs."
        )


def _redis_uri(db: int) -> str:
    """Build Redis URI for given DB index."""
    return f"{ILP_TEST_REDIS_URL}/{db}"


def _check_databases_are_distinct() -> None:
    """Verify that all test DB indices are distinct from each other."""
    dbs = [_DB_CACHE, _DB_BROKER, _DB_PROGRESS, _DB_RATE_LIMIT]
    if len(set(dbs)) != len(dbs):
        pytest.fail(
            f"Test DB indices must all be distinct: cache={_DB_CACHE}, broker={_DB_BROKER}, "
            f"progress={_DB_PROGRESS}, rate-limit={_DB_RATE_LIMIT}"
        )


def test_databases_are_distinct_and_isolated() -> None:
    """Verify that test DB indices 4-7 are all distinct and don't conflict with environment."""
    _check_url_validation()
    _check_databases_are_distinct()
    _check_db_isolation()


@pytest.mark.parametrize("role", ["broker", "progress", "rate-limit"])
def test_cache_isolation_does_not_affect_role(role: str) -> None:
    """Verify cache↔role isolation using key-based checks.

    Tests all three pairs around embedding-cache per D-2.3-03:
    - cache vs broker (Celery message queue)
    - cache vs progress (progress streams)
    - cache vs rate-limit (request rate limiting)

    Uses unique test keys and verifies isolation via exists() checks
    instead of FLUSHDB to ensure test safety.
    """
    _check_url_validation()
    _check_db_isolation()
    _check_databases_are_distinct()

    role_name = "rate_limit" if role == "rate-limit" else role

    db_map = {
        "cache": _DB_CACHE,
        "broker": _DB_BROKER,
        "progress": _DB_PROGRESS,
        "rate-limit": _DB_RATE_LIMIT,
    }

    cache_client = _client(_redis_uri(db_map["cache"]))
    role_client = _client(_redis_uri(db_map[role]))

    try:
        try:
            cache_client.ping()
            role_client.ping()
        except RedisError as exc:
            if os.environ.get("CI"):
                pytest.fail(f"Redis required for database-isolation integration test: {exc}")
            pytest.skip("Redis unavailable for database-isolation integration test")

        suffix = uuid4().hex

        # Use test key format (not production cache key format - verified elsewhere in unit tests)
        cache_key = f"ilp:test:redis-isolation:cache:{suffix}"
        role_key = f"ilp:test:redis-isolation:{role_name}:{suffix}"

        try:
            # Write keys to both clients
            assert role_client.set(role_key, b"role-value")
            assert cache_client.set(cache_key, b"cache-value")

            # Verify cache key is NOT visible in role DB
            cache_key_exists_in_role = role_client.exists(cache_key)
            assert cache_key_exists_in_role == 0, f"cache key must not exist in {role} DB"

            # Verify role key is NOT visible in cache DB
            role_key_exists_in_cache = cache_client.exists(role_key)
            assert role_key_exists_in_cache == 0, f"{role} key must not exist in cache DB"

            # Verify each key is visible in its own DB (using exists, which returns count)
            cache_key_exists_in_cache = cache_client.exists(cache_key)
            assert cache_key_exists_in_cache == 1, "cache key must exist in cache DB"

            role_key_exists_in_role = role_client.exists(role_key)
            assert role_key_exists_in_role == 1, f"{role} key must exist in {role} DB"

            # Verify the values are correct
            cache_value = cache_client.get(cache_key)
            assert cache_value == b"cache-value", "cache key value incorrect"

            role_value = role_client.get(role_key)
            assert role_value == b"role-value", f"{role} key value incorrect"

        finally:
            # Clean up - delete only our test keys
            role_client.delete(role_key)
            cache_client.delete(cache_key)
    finally:
        role_client.close()
        cache_client.close()


def test_client_effective_db_matches_expected() -> None:
    """Verify that Redis clients use the expected DB as assigned by test env vars.

    This catches cases where ?db= query parameter might be ignored or
    where URL parsing differs from redis-py behavior.
    """
    # Verify cache client uses expected DB
    cache_url = _redis_uri(_DB_CACHE)
    target = redis_target(cache_url)
    assert target is not None, f"Could not parse Redis URL: {cache_url}"
    expected_cache_db = target.database

    client = _client(cache_url)
    try:
        actual_db = client.connection_pool.connection_kwargs.get("db", 0)
        assert actual_db == expected_cache_db, (
            f"Cache client DB mismatch: expected {expected_cache_db}, got {actual_db}. "
            f"URL parsing may differ from redis-py."
        )
    finally:
        client.close()

    # Verify each test DB client uses its assigned DB
    db_map = {
        "broker": _DB_BROKER,
        "progress": _DB_PROGRESS,
        "rate-limit": _DB_RATE_LIMIT,
    }

    for role, expected_db in db_map.items():
        role_url = _redis_uri(expected_db)
        role_target = redis_target(role_url)
        assert role_target is not None, f"Could not parse Redis URL: {role_url}"

        role_client = _client(role_url)
        try:
            actual_db = role_client.connection_pool.connection_kwargs.get("db", 0)
            assert actual_db == expected_db, (
                f"{role} client DB mismatch: expected {expected_db}, got {actual_db}. "
                f"URL parsing may differ from redis-py."
            )
        finally:
            role_client.close()
