"""Test that the seed fixture contains exactly one pre-planted duplicate pair."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from src.app.seed.embeddings import cosine_similarity, fake_embedding

pytestmark = pytest.mark.unit

FIXTURE_PATH = Path(__file__).resolve().parents[3] / "tests" / "support" / "fixtures" / "seed" / "widgets.json"


WidgetDict = dict[str, Any]
GroupKey = tuple[str, str | None, str | None]

# Thresholds
DUPLICATE_SIM_THRESHOLD = 0.95
DUPLICATE_SIM_THRESHOLD_FLOAT32 = 0.9
MAX_UNRELATED_SIM = 0.9


def _load_widgets() -> list[WidgetDict]:
    with FIXTURE_PATH.open(encoding="utf-8") as f:
        data: list[WidgetDict] = json.load(f)
        return data


def _group_key(widget: WidgetDict) -> GroupKey:
    """Grouping key used by the normalizer: (kind, primitive_id, mode).

    For kind='code', primitive_id is ignored (treated as None).
    """
    kind: str = widget["kind"]
    if kind == "code":
        return (kind, None, None)
    return (kind, widget.get("primitive_id"), widget.get("mode"))


def _main_description(widget: WidgetDict) -> str:
    """Return the main (is_paraphrase=false) description text."""
    for desc in widget["descriptions"]:
        if not desc["is_paraphrase"]:
            text: str = desc["text"]
            return text
    raise ValueError(f"No main description found for widget {widget['directive_ref']}")


def _to_float32_and_back(vec: list[float]) -> list[float]:
    """Simulate float32 storage round-trip (pgvector/sklearn)."""
    arr = np.array(vec, dtype=np.float32).astype(np.float64)
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        return vec
    result: list[float] = (arr / norm).tolist()
    return result


class TestSeedWidgetDuplicates:
    """Verify the seed fixture has exactly one duplicate pair per normalizer grouping."""

    def test_fixture_loads(self) -> None:
        widgets = _load_widgets()
        assert len(widgets) >= 6  # original 6 + 1 duplicate = 7

    def test_directive_refs_unique(self) -> None:
        """All directive_ref values must be unique (DB constraint)."""
        widgets = _load_widgets()
        refs = [w["directive_ref"] for w in widgets]
        assert len(refs) == len(set(refs)), f"Duplicate directive_refs: {refs}"

    def test_exactly_one_duplicate_pair_per_group(self) -> None:
        """Within each (kind, primitive_id, mode) group, exactly one pair has cosine ≥ 0.95."""
        widgets = _load_widgets()

        # Group widgets by normalizer key
        groups: dict[GroupKey, list[WidgetDict]] = {}
        for w in widgets:
            key = _group_key(w)
            groups.setdefault(key, []).append(w)

        total_duplicate_pairs = 0
        duplicate_pair_info: dict[str, Any] | None = None

        for key, group in groups.items():
            if len(group) < 2:
                continue  # singletons can't have duplicates

            # Get main descriptions and embeddings
            descs = [_main_description(w) for w in group]
            vecs = [fake_embedding(d) for d in descs]

            # Check all pairs within this group
            group_duplicate_pairs = 0
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    sim = cosine_similarity(vecs[i], vecs[j])
                    if sim >= DUPLICATE_SIM_THRESHOLD:
                        group_duplicate_pairs += 1
                        total_duplicate_pairs += 1
                        duplicate_pair_info = {
                            "group_key": key,
                            "directive_refs": (group[i]["directive_ref"], group[j]["directive_ref"]),
                            "descriptions": (descs[i], descs[j]),
                            "similarity": sim,
                        }
                    # All pairs (including duplicates) should have descriptions that are different strings
                    assert descs[i] != descs[j], f"Identical descriptions in group {key}"

            # Each group should have at most one duplicate pair
            assert group_duplicate_pairs <= 1, f"Group {key} has {group_duplicate_pairs} duplicate pairs"

        # Overall: exactly one duplicate pair across all groups
        assert total_duplicate_pairs == 1, (
            f"Expected exactly 1 duplicate pair across all groups, found {total_duplicate_pairs}"
        )

        # Report the found duplicate for verification
        assert duplicate_pair_info is not None
        print(f"Found duplicate pair: {duplicate_pair_info}")

        # Verify the descriptions are different strings (not identical)
        desc1, desc2 = duplicate_pair_info["descriptions"]
        assert desc1 != desc2, "Duplicate pair has identical description strings"

        # Verify similarity is in expected range (≥ 0.95)
        dup_sim: float = duplicate_pair_info["similarity"]
        assert DUPLICATE_SIM_THRESHOLD <= dup_sim <= 1.0, (
            f"Duplicate similarity {dup_sim:.4f} not in [{DUPLICATE_SIM_THRESHOLD}, 1.0]"
        )

    def test_duplicate_pair_float32_stability(self) -> None:
        """Duplicate pair similarity must survive float32 round-trip (pgvector/sklearn)."""
        widgets = _load_widgets()

        # Find the key-terms group (should have 2 widgets)
        key_terms = [w for w in widgets if w.get("primitive_id") == "key-terms" and w["kind"] == "config"]
        assert len(key_terms) == 2

        descs = [_main_description(w) for w in key_terms]
        vecs = [fake_embedding(d) for d in descs]

        # Original similarity
        sim_orig = cosine_similarity(vecs[0], vecs[1])
        print(f"Duplicate similarity (original): {sim_orig:.6f}")

        # Float32 round-trip
        vecs_f32 = [_to_float32_and_back(v) for v in vecs]
        sim_f32 = cosine_similarity(vecs_f32[0], vecs_f32[1])
        print(f"Duplicate similarity (float32):  {sim_f32:.6f}")

        # Must remain above the clustering threshold after float32 conversion
        assert sim_f32 >= DUPLICATE_SIM_THRESHOLD_FLOAT32, (
            f"Duplicate similarity dropped below {DUPLICATE_SIM_THRESHOLD_FLOAT32} "
            f"after float32 round-trip: {sim_f32:.6f}"
        )
        # Should not degrade significantly
        assert sim_f32 >= sim_orig - 0.01, (
            f"Duplicate similarity degraded too much after float32: {sim_orig:.6f} -> {sim_f32:.6f}"
        )

    def test_no_cross_group_false_positives(self) -> None:
        """Widgets from different groups should not accidentally have high similarity."""
        widgets = _load_widgets()

        descs = [_main_description(w) for w in widgets]
        vecs = [fake_embedding(d) for d in descs]
        keys = [_group_key(w) for w in widgets]

        max_cross_sim = 0.0
        for i in range(len(widgets)):
            for j in range(i + 1, len(widgets)):
                if keys[i] != keys[j]:
                    sim = cosine_similarity(vecs[i], vecs[j])
                    max_cross_sim = max(max_cross_sim, sim)
                    assert sim < MAX_UNRELATED_SIM, (
                        f"Cross-group false positive: {widgets[i]['directive_ref']} vs "
                        f"{widgets[j]['directive_ref']} (groups {keys[i]} vs {keys[j]}) "
                        f"has similarity {sim:.4f} ≥ {MAX_UNRELATED_SIM}"
                    )

        print(f"Max cross-group cosine similarity: {max_cross_sim:.4f}")
        # Additional safety margin: should be well below 0.6
        assert max_cross_sim < 0.6, f"Max cross-group similarity {max_cross_sim:.4f} too high"

    def test_duplicate_has_different_params(self) -> None:
        """The duplicate widget should have different params from its original."""
        widgets = _load_widgets()

        # Find the key-terms group (should have 2 widgets)
        key_terms = [w for w in widgets if w.get("primitive_id") == "key-terms" and w["kind"] == "config"]
        assert len(key_terms) == 2

        params_set = {json.dumps(w["params"], sort_keys=True) for w in key_terms}
        assert len(params_set) == 2, "Duplicate should have different params"
