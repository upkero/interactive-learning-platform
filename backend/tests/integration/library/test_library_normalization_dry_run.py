"""Dry-run acceptance tests for story 2.8 library normalization.

Covers acceptance criteria from 05_Epic_2_Solver.md:
- 4565-4581 (subtask 2.8.1: dry-run on seed finds pre-seeded duplicates)
- 4557-4558 (acceptance criteria: dry-run doesn't change DB but logs decisions)
"""

import logging

import pytest

from src.app.contracts.widgets import WidgetKind
from src.app.services.quota.quota_ledger import QuotaLedger
from tests.support.library.normalization_helpers import (
    DynamicFakeLLMClient,
    _analyze_seed_clusters,
    _build_merge_decision_for_cluster,
    _get_seed_candidates,
    _run_normalizer,
    _seed_library,
    _snapshot_descriptions,
    _snapshot_widgets,
)
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Scenario C1: DRY-RUN ON SEED LIBRARY FINDS PRE-SEEDED DUPLICATE
# 05_Epic_2_Solver.md:4565-4581 (subtask 2.8.1)
# ---------------------------------------------------------------------------


async def test_c1_dry_run_finds_seeded_duplicate(
    session_factory: SessionFactory, ledger: QuotaLedger, caplog: pytest.LogCaptureFixture
) -> None:
    """05_Epic_2_Solver.md:4565-4581 — Dry-run on seed library finds the pre-seeded duplicate pair.

    The seed contains exactly one duplicate pair: wdg-key-terms and wdg-key-terms-dup
    (same kind=CONFIG, primitive_id=key-terms, mode=single, cosine≈0.9618).
    """
    # Arrange: seed the library
    await _seed_library(session_factory, ledger, fake_embeddings=True)

    # Analyze what clusters exist in the seed
    clusters = await _analyze_seed_clusters(session_factory)

    # There should be exactly 1 cluster (the pre-seeded duplicate pair)
    assert len(clusters) == 1, f"Expected 1 cluster in seed, found {len(clusters)}"

    cluster = clusters[0]
    assert len(cluster.widget_ids) == 2
    assert cluster.kind == WidgetKind.CONFIG
    assert cluster.primitive_id == "key-terms"
    assert cluster.mode == "single"
    assert cluster.cosine_similarity >= 0.95, f"Expected cosine >= 0.95, got {cluster.cosine_similarity:.4f}"

    # The two main descriptions should match the known pair
    desc_texts = set(cluster.main_descriptions)
    expected_texts = {
        "Show a glossary explaining the key terms mentioned in this part.",
        "Show a glossary explaining the key terms mentioned in the part.",
    }
    assert desc_texts == expected_texts, f"Descriptions mismatch: {desc_texts}"

    # Snapshot DB state BEFORE running normalizer
    async with session_factory() as session:
        widgets_before = await _snapshot_widgets(session)
        descs_before = await _snapshot_descriptions(session)

    # Now run the normalizer in dry-run mode
    dynamic_llm = DynamicFakeLLMClient()

    candidates = await _get_seed_candidates(session_factory)

    # Find the canonical widget
    cluster_widgets = [c for c in candidates if c.id in cluster.widget_ids]
    cluster_widgets.sort(key=lambda w: w.usage_count, reverse=True)
    canonical = cluster_widgets[0]

    decision = _build_merge_decision_for_cluster(cluster_widgets, canonical)
    dynamic_llm.set_response_factory(lambda _: decision)

    # Capture decision log
    caplog.set_level(logging.INFO, logger="grasp.decisions")

    report, metrics, _decisions = await _run_normalizer(
        session_factory,
        dry_run=True,
        llm=dynamic_llm,
    )

    # Assert report fields
    assert report.clusters_found == 1, f"clusters_found={report.clusters_found}"
    assert report.planned_merged == 1, f"planned_merged={report.planned_merged}"
    assert report.merged == 0, f"merged={report.merged} (dry-run must not merge)"
    assert report.rejected == 0, f"rejected={report.rejected}"
    assert report.errors == 0, f"errors={report.errors}"

    # Assert no DB changes - snapshot AFTER running normalizer
    async with session_factory() as session:
        widgets_after = await _snapshot_widgets(session)
        descs_after = await _snapshot_descriptions(session)

    assert widgets_after == widgets_before, "Widget rows changed in dry-run!"
    assert descs_after == descs_before, "Description rows changed in dry-run!"

    # Assert decision log contains the merge decision with dry_run=True
    merge_logs = [r for r in caplog.records if r.__dict__.get("event") == "library.merge"]
    assert len(merge_logs) == 1, f"Expected 1 library.merge log, got {len(merge_logs)}"

    log_extra = merge_logs[0].__dict__
    assert log_extra.get("canonical_id") == str(canonical.id)
    assert log_extra.get("merged_ids") == [str(cluster_widgets[1].id)]
    assert log_extra.get("rejected_ids") == []
    assert log_extra.get("dry_run") is True

    # Assert metrics show library.merges{outcome="merged"} == 1
    merge_counters = metrics.counters_named("library.merges")
    assert len(merge_counters) == 1
    assert merge_counters[0].labels.get("outcome") == "merged"

    # Report cluster info for PR
    print("\n=== CLUSTER REPORT (for PR) ===")
    print(f"Total candidates: {len(candidates)}")
    print(f"Total clusters found: {report.clusters_found}")
    for i, c in enumerate(clusters):
        print(f"\nCluster {i + 1}:")
        print(f"  Widget IDs: {[str(wid) for wid in c.widget_ids]}")
        print(f"  Kind: {c.kind.value}")
        print(f"  Primitive ID: {c.primitive_id}")
        print(f"  Mode: {c.mode}")
        print(f"  Main descriptions: {c.main_descriptions}")
        print(f"  Cosine similarity: {c.cosine_similarity:.4f}")
        print(f"  Usage counts: {c.usage_counts}")
        print(f"  Canonical candidate: {c.canonical_candidate}")
        print(f"  Canonical reason: {c.canonical_reason}")


# ---------------------------------------------------------------------------
# Scenario C3: DRY-RUN DOESN'T CHANGE DB BUT LOGGES ALL DECISIONS
# 05_Epic_2_Solver.md:4557-4558
# ---------------------------------------------------------------------------


async def test_c3_dry_run_no_db_changes_but_logs_decisions(
    session_factory: SessionFactory, ledger: QuotaLedger, caplog: pytest.LogCaptureFixture
) -> None:
    """05_Epic_2_Solver.md:4557-4558 — NORMALIZER_DRY_RUN=true changes no DB rows
    but writes all decisions to grasp.decisions.
    """
    # Arrange: seed the library
    await _seed_library(session_factory, ledger, fake_embeddings=True)

    # Get the cluster widgets
    candidates = await _get_seed_candidates(session_factory)

    clusters = await _analyze_seed_clusters(session_factory)
    cluster = clusters[0]
    cluster_widgets = [c for c in candidates if c.id in cluster.widget_ids]
    cluster_widgets.sort(key=lambda w: w.usage_count, reverse=True)
    canonical = cluster_widgets[0]

    # Snapshot DB state BEFORE
    async with session_factory() as session:
        widgets_before = await _snapshot_widgets(session)
        descs_before = await _snapshot_descriptions(session)

    # Capture decision log
    caplog.set_level(logging.INFO, logger="grasp.decisions")

    # ACT: Run normalizer in dry-run mode
    dynamic_llm = DynamicFakeLLMClient()
    decision = _build_merge_decision_for_cluster(cluster_widgets, canonical)
    dynamic_llm.set_response_factory(lambda _: decision)

    report, metrics, _ = await _run_normalizer(
        session_factory,
        dry_run=True,
        llm=dynamic_llm,
    )

    # Assert report: merged=0, planned_merged=1
    assert report.merged == 0
    assert report.planned_merged == 1
    assert report.rejected == 0

    # Assert NO DB changes - snapshot AFTER
    async with session_factory() as session:
        widgets_after = await _snapshot_widgets(session)
        descs_after = await _snapshot_descriptions(session)

    assert widgets_after == widgets_before, "Widget rows changed in dry-run!"
    assert descs_after == descs_before, "Description rows changed in dry-run!"

    # Assert decision logged with dry_run=True
    merge_logs = [r for r in caplog.records if r.__dict__.get("event") == "library.merge"]
    assert len(merge_logs) == 1
    log_extra = merge_logs[0].__dict__
    assert log_extra.get("canonical_id") == str(canonical.id)
    assert log_extra.get("merged_ids") == [str(cluster_widgets[1].id)]
    assert log_extra.get("dry_run") is True

    # Assert metrics show the merge decision
    merge_counters = metrics.counters_named("library.merges")
    assert len(merge_counters) == 1
    assert merge_counters[0].labels.get("outcome") == "merged"
