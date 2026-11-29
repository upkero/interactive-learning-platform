"""Redis URL utilities for embedding cache configuration.

This module provides functions to sanitize Redis URLs by removing timeout-related
query parameters that would otherwise override explicitly configured timeouts.
"""

import logging
import re
from urllib.parse import unquote_plus, urlsplit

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

        if decoded_key.lower() in _TIMEOUT_QUERY_PARAMS:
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

    This function strips ``socket_timeout``, ``socket_connect_timeout``, and
    ``timeout`` from the query string, logs a warning for each removed parameter,
    and returns the sanitized URL. All other URL components (scheme, auth, path,
    other query parameters like ``db``) are preserved unchanged, including
    their original percent-encoding.

    Args:
        url: A Redis connection URL.

    Returns:
        The URL with timeout query parameters removed.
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
            "Removed timeout-controlling query parameters from Redis URL: %s. "
            "Timeouts are controlled exclusively by EmbeddingsSettings.",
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
        A Redis URL with timeout parameters stripped, ready for ``Redis.from_url``.
    """
    return strip_redis_timeout_params(settings.cache_redis_url)
