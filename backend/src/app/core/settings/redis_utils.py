"""Redis URL utilities for embedding cache configuration.

This module provides functions to sanitize Redis URLs by removing timeout-related
query parameters that would otherwise override explicitly configured timeouts.
"""

import logging
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .embeddings import EmbeddingsSettings

logger = logging.getLogger(__name__)

# Query parameter names that control timeouts in redis-py URLs.
# These must NOT be allowed to override the explicitly configured timeouts
# from EmbeddingsSettings.
_TIMEOUT_QUERY_PARAMS = {
    "socket_timeout",
    "socket_connect_timeout",
    "timeout",  # Not a valid connection kwarg in redis-py 6.4.0; causes TypeError
}


def strip_redis_timeout_params(url: str) -> str:
    """Remove timeout-controlling query parameters from a Redis URL.

    redis-py's ``ConnectionPool.from_url`` gives URL query parameters priority
    over explicitly passed keyword arguments. This means a URL like
    ``redis://host:6379/3?socket_timeout=inf`` would override a finite
    ``socket_timeout=1.0`` passed to ``Redis.from_url``.

    This function strips ``socket_timeout``, ``socket_connect_timeout``, and
    ``timeout`` from the query string, logs a warning for each removed parameter,
    and returns the sanitized URL. All other URL components (scheme, auth, path,
    other query parameters like ``db``) are preserved unchanged.

    Args:
        url: A Redis connection URL.

    Returns:
        The URL with timeout query parameters removed.
    """
    parsed = urlsplit(url)
    query_params = parse_qsl(parsed.query, keep_blank_values=True)

    stripped = []
    kept = []
    for key, value in query_params:
        if key.lower() in _TIMEOUT_QUERY_PARAMS:
            stripped.append((key, value))
        else:
            kept.append((key, value))

    if stripped:
        stripped_repr = ", ".join(f"{k}={v!r}" for k, v in stripped)
        logger.warning(
            "Removed timeout-controlling query parameters from Redis URL: %s. "
            "Timeouts are controlled exclusively by EmbeddingsSettings.",
            stripped_repr,
        )

    new_query = urlencode(kept, doseq=True)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment))


def build_embeddings_redis_url(settings: EmbeddingsSettings) -> str:
    """Build the sanitized Redis URL for the embedding cache client.

    This is a convenience wrapper that applies ``strip_redis_timeout_params``
    to the URL from ``settings.cache_redis_url``.

    Args:
        settings: An ``EmbeddingsSettings`` instance.

    Returns:
        A Redis URL with timeout parameters stripped, ready for ``Redis.from_url``.
    """
    return strip_redis_timeout_params(settings.cache_redis_url)
