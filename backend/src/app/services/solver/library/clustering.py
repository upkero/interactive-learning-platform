"""Clustering utilities for library normalization."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

import numpy as np
from sklearn.cluster import AgglomerativeClustering  # type: ignore[import-untyped]

from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.widgets.statuses import WidgetKind


def cluster_by_similarity(ids: list[UUID], vectors: list[list[float]], *, threshold: float) -> list[list[UUID]]:
    """Clusters of 2+ widgets where similarity of EACH pair >= threshold.

    Uses AgglomerativeClustering with complete linkage and cosine metric.
    Complete linkage guarantees that the maximum distance within a cluster
    is < 1 - threshold, meaning ALL pairs have similarity >= threshold.
    """
    if len(ids) < 2:
        return []

    model = AgglomerativeClustering(
        n_clusters=None,
        metric="cosine",
        linkage="complete",  # maximum distance within cluster < 1 - threshold
        distance_threshold=1.0 - threshold,
    )

    labels = model.fit_predict(np.asarray(vectors, dtype=np.float32))

    groups: dict[int, list[UUID]] = defaultdict(list)
    for widget_id, label in zip(ids, labels, strict=True):
        groups[int(label)].append(widget_id)

    return [members for members in groups.values() if len(members) > 1]


@dataclass(frozen=True, slots=True)
class GroupKey:
    """Key for grouping widgets: (kind, primitive_id, mode).

    For kind=WidgetKind.CODE, primitive_id is forced to None so all code
    widgets of the same mode group together regardless of their primitive_id.
    """

    kind: WidgetKind
    primitive_id: str | None
    mode: str | None

    def __post_init__(self) -> None:
        if self.kind == WidgetKind.CODE:
            object.__setattr__(self, "primitive_id", None)


def group_by_key(
    widgets: Sequence[MergeCandidate],
) -> dict[GroupKey, list[MergeCandidate]]:
    """Group widgets by (kind, primitive_id, mode).

    For kind=WidgetKind.CODE, primitive_id is ignored (set to None in GroupKey).
    Widgets of different primitive_id or mode never merge.
    """
    groups: dict[GroupKey, list[MergeCandidate]] = defaultdict(list)
    for w in widgets:
        key = GroupKey(w.kind, w.primitive_id, w.mode)
        groups[key].append(w)
    return groups
