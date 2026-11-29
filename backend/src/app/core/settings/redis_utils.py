"""Redis URL utilities for embedding cache configuration.

This module provides functions to parse and sanitize Redis URLs using the same
parser as redis-py, ensuring timeout parameters from URLs never override the
explicitly configured timeouts from EmbeddingsSettings.
"""

import logging
from typing import Any

from redis.asyncio.connection import ConnectionPool
from redis.asyncio.connection import parse_url as redis_parse_url
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from .embeddings import EmbeddingsSettings

logger = logging.getLogger(__name__)

# Query parameter names that control timeouts and retries in redis-py URLs.
# These must NOT be allowed to override the explicitly configured values
# from EmbeddingsSettings.
_TIMEOUT_AND_RETRY_QUERY_PARAMS = {
    "socket_timeout",
    "socket_connect_timeout",
    "timeout",  # Not a valid connection kwarg in redis-py 6.4.0; causes TypeError
    "retry_on_timeout",
    "retry_on_error",
}


def create_embeddings_redis_connection_kwargs(
    settings: EmbeddingsSettings,
) -> dict[str, Any]:
    """Parse connection options before the cache pool applies its timeout policy.

    Malformed parameter names raise ValueError when the pool is built, before
    the first Redis connection.
    """
    parsed = redis_parse_url(settings.cache_redis_url)
    for key in parsed:
        if key.startswith(("?", "&")):
            raise ValueError(
                f"Invalid Redis URL: query string contains malformed parameter name {key!r}. "
                "Use a single '?' to start the query string (e.g., 'redis://host:6379/3?db=5')."
            )

    timeout_keys = _TIMEOUT_AND_RETRY_QUERY_PARAMS
    sanitized = {k: v for k, v in parsed.items() if k not in timeout_keys}

    # Log if we stripped any timeout/retry params (for debugging/visibility)
    stripped_keys = set(parsed.keys()) & timeout_keys
    if stripped_keys:
        logger.warning(
            "Ignored timeout/retry query parameters from Redis URL (using EmbeddingsSettings instead): %s",
            ", ".join(sorted(stripped_keys)),
        )

    return sanitized


def create_embeddings_redis_pool(settings: EmbeddingsSettings) -> ConnectionPool:
    """Create a ConnectionPool for the embedding cache with explicit timeouts and retry.

    This is a convenience function that combines ``create_embeddings_redis_connection_kwargs``
    with the explicit timeout and retry configuration from ``EmbeddingsSettings``.

    Args:
        settings: An ``EmbeddingsSettings`` instance.

    Returns:
        A ``ConnectionPool`` configured with the sanitized URL options and explicit
        ``socket_timeout``, ``socket_connect_timeout``, and ``retry=Retry(NoBackoff(), 0)``.
    """
    kwargs = create_embeddings_redis_connection_kwargs(settings)
    return ConnectionPool(
        **kwargs,
        socket_timeout=settings.cache_socket_timeout_seconds,
        socket_connect_timeout=settings.cache_socket_connect_timeout_seconds,
        retry=Retry(NoBackoff(), 0),
    )


__all__ = [
    "create_embeddings_redis_connection_kwargs",
    "create_embeddings_redis_pool",
]
