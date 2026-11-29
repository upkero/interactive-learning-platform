"""Unit tests for the deterministic fake embedding function."""

import math

import numpy as np
import pytest

from src.app.seed.embeddings import EMBEDDING_DIM, cosine_similarity, fake_embedding

pytestmark = pytest.mark.unit


def _to_float32_and_back(vec: list[float]) -> list[float]:
    """Simulate float32 storage round-trip (pgvector/sklearn)."""
    arr = np.array(vec, dtype=np.float32).astype(np.float64)
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        return vec
    result: list[float] = (arr / norm).tolist()
    return result


class TestFakeEmbeddingProperties:
    """Test mathematical properties of fake_embedding."""

    def test_dimension(self) -> None:
        """Output vector has exactly EMBEDDING_DIM components."""
        vec = fake_embedding("test text")
        assert len(vec) == EMBEDDING_DIM
        assert EMBEDDING_DIM == 1024

    def test_unit_norm(self) -> None:
        """Output vector has L2 norm = 1 (within floating point tolerance)."""
        vec = fake_embedding("any text here")
        norm = math.sqrt(sum(v * v for v in vec))
        assert abs(norm - 1.0) < 1e-6

    def test_deterministic(self) -> None:
        """Same text always produces the same vector."""
        text = "Show a glossary explaining the key terms mentioned in this part."
        v1 = fake_embedding(text)
        v2 = fake_embedding(text)
        assert v1 == v2

    def test_different_texts_different_vectors(self) -> None:
        """Different texts produce different vectors (with very high probability)."""
        v1 = fake_embedding("completely different text about something else")
        v2 = fake_embedding("another unrelated piece of content here")
        assert v1 != v2


class TestFakeEmbeddingSimilarity:
    """Test cosine similarity behavior for similar vs unrelated texts."""

    def test_near_duplicate_texts_high_similarity(self) -> None:
        """Texts differing by only a word have cosine ≥ 0.95."""
        text1 = "Show a glossary explaining the key terms mentioned in this part."
        text2 = "Show a glossary explaining the key terms mentioned in the part."
        v1 = fake_embedding(text1)
        v2 = fake_embedding(text2)
        sim = cosine_similarity(v1, v2)
        # This is the critical threshold for the normalizer dry-run
        assert sim >= 0.95, f"Near-duplicate similarity {sim:.4f} < 0.95"

    def test_near_duplicate_texts_float32_stability(self) -> None:
        """Near-duplicate similarity must survive float32 round-trip (pgvector/sklearn)."""
        text1 = "Show a glossary explaining the key terms mentioned in this part."
        text2 = "Show a glossary explaining the key terms mentioned in the part."
        v1 = fake_embedding(text1)
        v2 = fake_embedding(text2)

        sim_orig = cosine_similarity(v1, v2)

        # Float32 round-trip
        v1_f32 = _to_float32_and_back(v1)
        v2_f32 = _to_float32_and_back(v2)
        sim_f32 = cosine_similarity(v1_f32, v2_f32)

        print(f"Near-duplicate similarity: {sim_orig:.6f} -> {sim_f32:.6f} (float32)")

        # Must remain above the clustering threshold after float32 conversion
        assert sim_f32 >= 0.9, f"Near-duplicate similarity dropped below 0.9 after float32 round-trip: {sim_f32:.6f}"
        # Should not degrade significantly
        assert sim_f32 >= sim_orig - 0.01, (
            f"Near-duplicate similarity degraded too much after float32: {sim_orig:.6f} -> {sim_f32:.6f}"
        )

    def test_identical_texts_perfect_similarity(self) -> None:
        """Identical texts have cosine = 1.0."""
        text = "Show a glossary explaining the key terms mentioned in this part."
        v1 = fake_embedding(text)
        v2 = fake_embedding(text)
        sim = cosine_similarity(v1, v2)
        assert abs(sim - 1.0) < 1e-6

    def test_unrelated_texts_low_similarity(self) -> None:
        """Unrelated texts from seed corpus have cosine < 0.9."""
        # These are main descriptions from different widgets in widgets.json
        texts = [
            "Show a glossary explaining the key terms mentioned in this part.",
            "Multiple-choice question about the role of the topic tree.",
            "Two-sided flash card for revising the definition of a semantic chunk.",
            "Interactive animation that visibly demonstrates gradient descent steps.",
            "Exercise for ordering the main steps of the processing pipeline.",
            "Fill-in-the-blank task about the quota ledger operations.",
        ]
        vectors = [fake_embedding(t) for t in texts]

        max_sim = 0.0
        for i in range(len(vectors)):
            for j in range(i + 1, len(vectors)):
                sim = cosine_similarity(vectors[i], vectors[j])
                max_sim = max(max_sim, sim)
                # No pair should reach the duplicate threshold
                assert sim < 0.9, f"Unrelated pair ({i},{j}) similarity {sim:.4f} ≥ 0.9"

        # Record the actual maximum for reporting
        print(f"Max cosine among unrelated seed texts: {max_sim:.4f}")

    def test_cosine_symmetry(self) -> None:
        """Cosine similarity is symmetric."""
        v1 = fake_embedding("text one")
        v2 = fake_embedding("text two")
        assert abs(cosine_similarity(v1, v2) - cosine_similarity(v2, v1)) < 1e-10

    def test_cosine_self_is_one(self) -> None:
        """Cosine of a vector with itself is 1.0."""
        v = fake_embedding("some text")
        assert abs(cosine_similarity(v, v) - 1.0) < 1e-6
