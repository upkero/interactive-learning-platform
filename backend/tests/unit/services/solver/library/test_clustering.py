"""Unit tests for clustering utilities."""

import math
from datetime import datetime
from uuid import uuid4

import numpy as np
import pytest

from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.widgets.statuses import WidgetKind
from src.app.services.solver.library.clustering import (
    GroupKey,
    cluster_by_similarity,
    group_by_key,
)

pytestmark = pytest.mark.unit


def _normalized(vec: list[float]) -> np.ndarray:
    """Return normalized unit vector."""
    arr = np.asarray(vec, dtype=np.float64)
    return arr / np.linalg.norm(arr)


def _cos(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two vectors (assumed normalized)."""
    return float(np.dot(_normalized(a), _normalized(b)))


def test_cluster_by_similarity_all_similar_exact() -> None:
    """Three vectors with exact pairwise cosine 0.95 -> one cluster."""
    # e1 = (1, 0, 0)
    # e2 = (0.95, sqrt(1-0.95^2), 0)
    # e3 = (0.95, 0.1521, sqrt(1-0.95^2-0.1521^2))
    # All pairwise cosines = 0.95
    cos_val = 0.95
    e1 = [1.0, 0.0, 0.0]
    e2 = [cos_val, math.sqrt(1.0 - cos_val**2), 0.0]
    # e3: dot with e1 = 0.95 -> x = 0.95
    # dot with e2 = 0.95 -> 0.95*0.95 + y*sqrt(1-0.95^2) = 0.95
    # y = (0.95 - 0.95^2) / sqrt(1-0.95^2) = 0.95*(1-0.95)/sqrt(1-0.95^2)
    y3 = (cos_val - cos_val**2) / math.sqrt(1.0 - cos_val**2)
    z3 = math.sqrt(1.0 - cos_val**2 - y3**2)
    e3 = [cos_val, y3, z3]

    # Verify exact cosines
    assert abs(_cos(e1, e2) - 0.95) < 1e-6
    assert abs(_cos(e1, e3) - 0.95) < 1e-6
    assert abs(_cos(e2, e3) - 0.95) < 1e-6

    ids = [uuid4() for _ in range(3)]
    vectors = [e1, e2, e3]
    clusters = cluster_by_similarity(ids, vectors, threshold=0.9)
    assert len(clusters) == 1
    assert set(clusters[0]) == set(ids)


def test_cluster_by_similarity_chain_exact() -> None:
    """Chain AB=0.93, BC=0.93, AC=0.85 -> A and C not in same cluster with threshold 0.9."""
    # A = (1, 0, 0)
    # B = (0.93, sqrt(1-0.93^2), 0)
    # C = (0.85, y, z) where cos(A,C)=0.85, cos(B,C)=0.93
    # cos(A,C) = 0.85 -> Cx = 0.85
    # cos(B,C) = 0.93 -> 0.93*0.85 + Cy*sqrt(1-0.93^2) = 0.93
    # Cy = (0.93 - 0.93*0.85) / sqrt(1-0.93^2) = 0.93*(1-0.85)/sqrt(1-0.93^2)
    cos_ab = 0.93
    cos_ac = 0.85
    cos_bc = 0.93

    A = [1.0, 0.0, 0.0]
    B = [cos_ab, math.sqrt(1.0 - cos_ab**2), 0.0]

    Cx = cos_ac
    Cy = (cos_bc - cos_ab * cos_ac) / math.sqrt(1.0 - cos_ab**2)
    Cz = math.sqrt(1.0 - Cx**2 - Cy**2)
    C = [Cx, Cy, Cz]

    # Verify exact cosines
    assert abs(_cos(A, B) - 0.93) < 1e-6
    assert abs(_cos(B, C) - 0.93) < 1e-6
    assert abs(_cos(A, C) - 0.85) < 1e-6

    ids = [uuid4() for _ in range(3)]
    vectors = [A, B, C]
    clusters = cluster_by_similarity(ids, vectors, threshold=0.9)
    # Complete linkage: max distance in cluster < 0.1
    # dist(A,B)=0.07, dist(B,C)=0.07, dist(A,C)=0.15
    # A and C cannot be in same cluster (max dist would be 0.15 > 0.1)
    # So we get one cluster of size 2 (either {A,B} or {B,C}) and one singleton (filtered)
    assert len(clusters) == 1
    assert len(clusters[0]) == 2
    # A and C must not be together
    cluster_ids = set(clusters[0])
    assert not (ids[0] in cluster_ids and ids[2] in cluster_ids)


def test_cluster_by_similarity_empty_and_single() -> None:
    """Empty or single element returns empty list."""
    assert cluster_by_similarity([], [], threshold=0.9) == []
    assert cluster_by_similarity([uuid4()], [[1.0, 0.0, 0.0]], threshold=0.9) == []


def test_cluster_by_similarity_two_below_threshold() -> None:
    """Two vectors below threshold -> no clusters."""
    ids = [uuid4(), uuid4()]
    # cos(60°) = 0.5
    vectors = [[1.0, 0.0, 0.0], [0.5, math.sqrt(3) / 2, 0.0]]
    clusters = cluster_by_similarity(ids, vectors, threshold=0.9)
    assert clusters == []


@pytest.mark.parametrize(
    ("threshold", "vectors"),
    [
        (1.0, [[1.0, 0.0], [1.0, 0.0]]),
        (1.0, [[1.0, 1.0, 7.0], [1.0, 1.0, 7.0]]),
        (0.9, [[1.0, 0.0], [0.9, math.sqrt(1.0 - 0.9**2)]]),
        (0.0, [[1.0, 0.0], [0.0, 1.0]]),
    ],
)
def test_cluster_includes_pairs_on_the_cosine_threshold(threshold: float, vectors: list[list[float]]) -> None:
    ids = [uuid4(), uuid4()]
    assert cluster_by_similarity(ids, vectors, threshold=threshold) == [ids]


def test_group_key_code_ignores_primitive_id() -> None:
    """For kind=WidgetKind.CODE, primitive_id is ignored in grouping."""
    key1 = GroupKey(WidgetKind.CODE, "prim1", "mode1")
    key2 = GroupKey(WidgetKind.CODE, "prim2", "mode1")
    assert key1 == key2
    assert hash(key1) == hash(key2)
    # primitive_id forced to None
    assert key1.primitive_id is None
    assert key2.primitive_id is None

    # Different mode -> different key
    key3 = GroupKey(WidgetKind.CODE, "prim1", "mode2")
    assert key1 != key3


def test_group_key_config_respects_primitive_id() -> None:
    """For kind=WidgetKind.CONFIG, primitive_id is respected."""
    key1 = GroupKey(WidgetKind.CONFIG, "prim1", "mode1")
    key2 = GroupKey(WidgetKind.CONFIG, "prim2", "mode1")
    assert key1 != key2
    assert key1.primitive_id == "prim1"
    assert key2.primitive_id == "prim2"


def test_group_key_config_respects_mode() -> None:
    """For kind=WidgetKind.CONFIG, mode is respected."""
    key1 = GroupKey(WidgetKind.CONFIG, "prim1", "mode1")
    key2 = GroupKey(WidgetKind.CONFIG, "prim1", "mode2")
    assert key1 != key2


def test_group_by_key_separates_by_primitive_and_mode() -> None:
    """Widgets with different primitive_id or mode go to different groups."""
    now = datetime.now()
    emb = [0.1, 0.2, 0.3]

    w1 = MergeCandidate(
        id=uuid4(),
        kind=WidgetKind.CONFIG,
        primitive_id="prim1",
        mode="mode1",
        description="widget 1",
        embedding=emb,
        usage_count=10,
        created_at=now,
    )
    w2 = MergeCandidate(
        id=uuid4(),
        kind=WidgetKind.CONFIG,
        primitive_id="prim2",  # different primitive
        mode="mode1",
        description="widget 2",
        embedding=emb,
        usage_count=5,
        created_at=now,
    )
    w3 = MergeCandidate(
        id=uuid4(),
        kind=WidgetKind.CONFIG,
        primitive_id="prim1",
        mode="mode2",  # different mode
        description="widget 3",
        embedding=emb,
        usage_count=3,
        created_at=now,
    )

    groups = group_by_key([w1, w2, w3])
    assert len(groups) == 3
    # Each widget in its own group
    for group in groups.values():
        assert len(group) == 1


def test_group_by_key_code_groups_by_mode_only() -> None:
    """Code widgets group by mode only, ignoring primitive_id."""
    now = datetime.now()
    emb = [0.1, 0.2, 0.3]

    w1 = MergeCandidate(
        id=uuid4(),
        kind=WidgetKind.CODE,
        primitive_id="prim1",
        mode="edit",
        description="code widget 1",
        embedding=emb,
        usage_count=10,
        created_at=now,
    )
    w2 = MergeCandidate(
        id=uuid4(),
        kind=WidgetKind.CODE,
        primitive_id="prim2",  # different primitive, should be ignored
        mode="edit",
        description="code widget 2",
        embedding=emb,
        usage_count=5,
        created_at=now,
    )
    w3 = MergeCandidate(
        id=uuid4(),
        kind=WidgetKind.CODE,
        primitive_id="prim1",
        mode="view",  # different mode
        description="code widget 3",
        embedding=emb,
        usage_count=3,
        created_at=now,
    )

    groups = group_by_key([w1, w2, w3])
    assert len(groups) == 2
    # w1 and w2 should be together (same mode "edit")
    edit_group = None
    view_group = None
    for key, group in groups.items():
        if key.mode == "edit":
            edit_group = group
        elif key.mode == "view":
            view_group = group

    assert edit_group is not None
    assert len(edit_group) == 2
    assert view_group is not None
    assert len(view_group) == 1
