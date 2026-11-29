"""Redis URL utilities for embedding cache configuration.

This module provides functions to parse and sanitize Redis URLs using the same
parser as redis-py, ensuring timeout parameters from URLs never override the
explicitly configured timeouts from EmbeddingsSettings.
"""

import logging
import re
from typing import Any
from urllib.parse import unquote_plus, urlsplit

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

# Regex to match query parameters (key=value or key) in a query string.
# Handles both first param (no leading separator) and subsequent params (& or ?).
# Groups: (leading_separator_or_empty, key, value_or_none)
_PARAM_RE = re.compile(r"(?:^|[?&])([^=&]+)(?:=([^&#]*))?")


def _decode_param_name(raw_name: str) -> str:
    """Decode a query parameter name per redis-py / urllib.parse.parse_qs semantics.

    redis-py uses urllib.parse.parse_qs which applies unquote_plus to parameter names:
    - Percent-decoding (%XX → character)
    - Plus sign (+) → space

    This must match exactly so that encoded names like ``socket%5Ftimeout``
    are recognized as ``socket_timeout``.
    """
    return unquote_plus(raw_name)


def _strip_timeout_params_from_query(query: str) -> tuple[str, list[tuple[str, str]]]:
    """Remove timeout-controlling parameters from a query string.

    Returns the sanitized query string and a list of stripped (key, value) pairs.
    Preserves original percent-encoding and parameter order for non-timeout params.

    Parameter names are decoded using the same semantics as redis-py's
    urllib.parse.parse_qs (unquote_plus: percent-decoding + plus→space)
    before comparison against the timeout parameter set. This ensures that
    percent-encoded names like ``socket%5Ftimeout`` or ``%73ocket_connect_timeout``
    are correctly identified and stripped.
    """
    if not query:
        return "", []

    stripped: list[tuple[str, str]] = []
    kept_parts: list[str] = []

    def replace_match(match: re.Match[str]) -> str:
        # match.group(0) is the full match including leading separator
        # match.group(1) is the key
        # match.group(2) is the value (or None if no =)
        full_match = match.group(0)
        raw_key = match.group(1)
        value = match.group(2) if match.group(2) is not None else ""

        # Decode the parameter name exactly as redis-py does (unquote_plus)
        decoded_key = _decode_param_name(raw_key)

        if decoded_key.lower() in _TIMEOUT_AND_RETRY_QUERY_PARAMS:
            # Log with the decoded name for clarity, but keep raw for record
            stripped.append((raw_key, value))
            return ""  # Remove this parameter entirely
        # Keep the parameter as-is (preserving original encoding and separator)
        kept_parts.append(full_match)
        return full_match

    # Substitute timeout params with empty string
    _ = _PARAM_RE.sub(replace_match, query)

    # Reconstruct query from kept parts (preserving original order and encoding)
    new_query = "".join(kept_parts)

    # Clean up any leading & or ? that might be left at the start
    new_query = new_query.lstrip("&?")

    return new_query, stripped


def strip_redis_timeout_params(url: str) -> str:
    """Remove timeout-controlling query parameters from a Redis URL.

    redis-py's ``ConnectionPool.from_url`` gives URL query parameters priority
    over explicitly passed keyword arguments. This means a URL like
    ``redis://host:6379/3?socket_timeout=inf`` would override a finite
    ``socket_timeout=1.0`` passed to ``Redis.from_url``.

    This function strips ``socket_timeout``, ``socket_connect_timeout``, ``timeout``,
    ``retry_on_timeout``, and ``retry_on_error`` from the query string, logs a warning
    for each removed parameter, and returns the sanitized URL. All other URL components
    (scheme, auth, path, other query parameters like ``db``) are preserved unchanged,
    including their original percent-encoding.

    Args:
        url: A Redis connection URL.

    Returns:
        The URL with timeout and retry query parameters removed.
    """
    # Split URL into base (scheme://netloc/path) + query + fragment
    # Using urlsplit to correctly identify the query and fragment boundaries
    parsed = urlsplit(url)
    base_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

    # Process query string
    new_query, stripped = _strip_timeout_params_from_query(parsed.query)

    if stripped:
        # Log with decoded names for clarity (matching redis-py semantics)
        stripped_repr = ", ".join(f"{_decode_param_name(k)}={v!r} (raw: {k}={v!r})" for k, v in stripped)
        logger.warning(
            "Removed timeout/retry-controlling query parameters from Redis URL: %s. "
            "Timeouts and retry policy are controlled exclusively by EmbeddingsSettings.",
            stripped_repr,
        )

    # Reassemble URL manually to preserve exact scheme format (e.g., unix:///)
    if new_query:
        return f"{base_url}?{new_query}"
    return base_url


def build_embeddings_redis_url(settings: EmbeddingsSettings) -> str:
    """Build the sanitized Redis URL for the embedding cache client.

    This is a convenience wrapper that applies ``strip_redis_timeout_params``
    to the URL from ``settings.cache_redis_url``.

    Args:
        settings: An ``EmbeddingsSettings`` instance.

    Returns:
        A Redis URL with timeout/retry parameters stripped, ready for ``Redis.from_url``.
    """
    return strip_redis_timeout_params(settings.cache_redis_url)


def _validate_redis_url_no_malformed_query(url: str) -> None:
    """Validate that the Redis URL does not contain malformed query strings.

    A double ``?`` in the query string (e.g., ``redis://host:6379/3??param=value``)
    causes redis-py's parser to treat the leading ``?`` as part of the parameter name,
    resulting in keys like ``?socket_timeout`` that bypass timeout filtering.

    This function uses redis-py's own parser to detect such malformed URLs and raises
    a clear validation error if found.

    Args:
        url: A Redis connection URL.

    Raises:
        ValueError: If the URL contains malformed query parameters (keys starting with
            ``?`` or ``&``).
    """
    parsed = redis_parse_url(url)
    for key in parsed:
        if key.startswith("?") or key.startswith("&"):
            raise ValueError(
                f"Invalid Redis URL: query string contains malformed parameter name {key!r}. "
                f"Double '?' or leading '&' in query string is not allowed. "
                f"Use a single '?' to start the query string (e.g., 'redis://host:6379/3?db=5')."
            )


def create_embeddings_redis_connection_kwargs(
    settings: EmbeddingsSettings,
) -> dict[str, Any]:
    """Parse the Redis URL and return sanitized connection kwargs for the pool.

    This is the PREFERRED way to create the embedding cache Redis client. It uses
    redis-py's own URL parser (``redis.asyncio.connection.parse_url``), removes all
    timeout and retry parameters from the parsed options, and returns the remaining
    connection kwargs. The caller should then explicitly set ``socket_timeout``,
    ``socket_connect_timeout``, and ``retry`` when creating the ``ConnectionPool``.

    This ensures:
    - URL parameters for host, port, db, auth, TLS, unix socket, keepalive, etc.
      are preserved exactly as redis-py parses them.
    - Timeout and retry parameters from the URL are IGNORED; only the values from
      ``EmbeddingsSettings`` are used.
    - Malformed URLs (e.g., double ``?``) are rejected with a clear error at
      configuration time, not at runtime.

    Args:
        settings: An ``EmbeddingsSettings`` instance containing the Redis URL and
            timeout configuration.

    Returns:
        A dictionary of connection kwargs suitable for passing to
        ``ConnectionPool(**kwargs)``, with timeout/retry params removed.

    Raises:
        ValueError: If the URL is malformed (e.g., double ``?`` in query string).
    """
    url = settings.cache_redis_url

    # Validate URL early - reject malformed query strings
    _validate_redis_url_no_malformed_query(url)

    # Parse with redis-py's own parser (same as ConnectionPool.from_url uses)
    parsed = redis_parse_url(url)

    # Remove timeout and retry parameters that would override our explicit config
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
    "build_embeddings_redis_url",
    "create_embeddings_redis_connection_kwargs",
    "create_embeddings_redis_pool",
    "strip_redis_timeout_params",
]
