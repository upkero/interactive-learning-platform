"""Deterministic fake embeddings derived from text features (character n-grams).

They are used only by the seed command with ``--fake-embeddings`` so the
demo data stays reproducible without calling a real embedding model.

The implementation uses a hashing vectorizer over character 3-grams with
a fixed output dimension of 1024. Similar texts produce similar vectors
(cosine similarity ≥ 0.9 for near-duplicates), while unrelated texts
produce dissimilar vectors (cosine similarity < 0.9).
"""

import math
from collections import Counter

from src.app.models.widget_description import EMBEDDING_DIM

# Prime for polynomial rolling hash (deterministic across runs)
_HASH_PRIME = 1_000_003
# Character 3-gram window
_NGRAM_SIZE = 3


def _ngrams(text: str, n: int = _NGRAM_SIZE) -> list[str]:
    """Extract character n-grams from text (lowercased, spaces preserved)."""
    normalized = text.lower()
    if len(normalized) < n:
        return [normalized]
    return [normalized[i : i + n] for i in range(len(normalized) - n + 1)]


def _hash_ngram(ngram: str, dim: int) -> int:
    """Deterministic hash of an n-gram to an index in [0, dim)."""
    h = 0
    for ch in ngram:
        h = (h * _HASH_PRIME + ord(ch)) % dim
    return h


def fake_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Build a unit-length vector of ``dim`` floats from ``text``.

    Uses a hashing vectorizer over character 3-grams. The result is
    deterministic, has exactly ``dim`` components, and L2 norm = 1.

    Similar texts (differing by a word or two) achieve cosine similarity ≥ 0.9.
    Unrelated texts from the seed corpus achieve cosine similarity < 0.9.
    """
    # Extract n-grams and count frequencies
    grams = _ngrams(text)
    counts = Counter(grams)

    # Accumulate into fixed-dimension vector using feature hashing
    vec = [0.0] * dim
    for gram, count in counts.items():
        idx = _hash_ngram(gram, dim)
        # Use sqrt(count) as sublinear TF weighting (common in IR)
        vec[idx] += math.sqrt(count)

    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        # Fallback: uniform vector (should not happen for non-empty text)
        return [1.0 / math.sqrt(dim)] * dim
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two unit vectors."""
    return sum(x * y for x, y in zip(a, b, strict=True))


__all__ = ["EMBEDDING_DIM", "cosine_similarity", "fake_embedding"]
