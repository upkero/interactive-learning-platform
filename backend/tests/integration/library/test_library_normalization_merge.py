"""Merge acceptance tests for story 2.8 library normalization.

Covers acceptance criteria from 05_Epic_2_Solver.md:
- 4554-4555 (acceptance criteria: after merge widget disappears from search but page renders)
- 4583-4600 (subtask 2.8.2: integration test of merge passes)
"""

import json
from typing import cast
from uuid import UUID

import pytest

from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.models.widget import Widget
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.user_material_repository import UserMaterialRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.seed.dev_seed import BOB_EMAIL
from src.app.services.documents.part_query_service import PartQueryService
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.widgets.widget_search import WidgetSearch
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient
from tests.support.library.normalization_helpers import (
    DynamicFakeLLMClient,
    _build_merge_decision_for_cluster,
    _compute_cosine_similarity,
    _find_key_terms_pair,
    _get_seed_candidates,
    _run_normalizer,
    _seed_library,
    _setup_part_with_widget_slot,
)
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


async def _get_part_widget_slot(
    session_factory: SessionFactory,
    user_id: UUID,
    part_id: UUID,
) -> dict[str, object] | None:
    """Get the widget slot from a published part."""
    storage = FakeObjectStorageClient()
    pqs = PartQueryService(
        session_factory=session_factory,
        parts=DocumentPartRepository,
        materials=UserMaterialRepository,
        images=ImageRepository,  # Use real repo to satisfy protocol
        widgets=WidgetRepository,
        storage=storage,
    )
    part_details = await pqs.get(user_id=user_id, part_id=part_id)
    if not part_details.content:
        return None
    content: dict[str, object] = part_details.content
    slots: dict[str, object] = cast(dict[str, object], content.get("widgets", {}))
    slot = next(iter(slots.values())) if slots else None
    return cast(dict[str, object] | None, slot)


async def test_c2_after_merge_widget_gone_from_search_but_page_renders(
    session_factory: SessionFactory, ledger: QuotaLedger
) -> None:
    """05_Epic_2_Solver.md:4554-4555, 4583-4600 — After merge, merged widget not in WidgetSearch.search,
    but PartQueryService.get still renders the page with the merged widget's slot.

    Uses the pre-seeded duplicate pair (wdg-key-terms and wdg-key-terms-dup) which have
    cosine similarity ~0.9618. Updates the published part's content JSON to include a
    widget slot referencing the widget that WILL BE MERGED.
    """
    # Arrange: seed library
    await _seed_library(session_factory, ledger, fake_embeddings=True)

    candidates = await _get_seed_candidates(session_factory)

    # Find the key-terms pair and verify high similarity
    predicted_canonical, predicted_to_merge = await _find_key_terms_pair(candidates)

    similarity = _compute_cosine_similarity(predicted_canonical.embedding, predicted_to_merge.embedding)
    assert similarity >= 0.95, f"Pre-seeded pair similarity too low: {similarity:.4f}"

    canonical_id, to_merge_id = predicted_canonical.id, predicted_to_merge.id

    # Set up published part with a widget slot referencing the widget that WILL BE MERGED
    # This tests the requirement: "page referencing a merged widget renders as before"
    async with session_factory() as session:
        bob = await UserRepository(session).get_by_email(BOB_EMAIL)
        assert bob is not None
        bob_id = bob.id

    part_id = await _setup_part_with_widget_slot(
        session_factory,
        bob_id,
        to_merge_id,  # Reference the widget that will be merged
        "wdg-key-terms-dup",
    )

    # Store the expected params (the merged widget's params)
    expected_params = predicted_to_merge.params_json
    assert expected_params is not None
    expected_params_dict = json.loads(expected_params)

    # BEFORE merge: WidgetSearch should return both widgets
    async with session_factory() as session:
        search = WidgetSearch(WidgetRepository(session))
        results_before = await search.search(predicted_canonical.embedding, limit=10)
        result_ids_before = {r.id for r in results_before}

    assert canonical_id in result_ids_before, "Canonical widget should be in search before merge"
    assert to_merge_id in result_ids_before, "To-merge widget should be in search before merge"

    # BEFORE merge: PartQueryService should render the part with the merged widget's slot filled
    slot_before = await _get_part_widget_slot(session_factory, bob_id, part_id)
    assert slot_before is not None, "Widget slot should be present before merge"
    assert slot_before.get("primitive_id") == "key-terms"
    assert slot_before.get("mode") == "single"
    assert slot_before.get("params") == expected_params_dict

    # ACT: Run normalizer with dry_run=False to merge the duplicate
    dynamic_llm = DynamicFakeLLMClient()

    # Build decision confirming the merge
    canonical_mc = MergeCandidate(
        id=predicted_canonical.id,
        kind=predicted_canonical.kind,
        primitive_id=predicted_canonical.primitive_id,
        mode=predicted_canonical.mode,
        description=predicted_canonical.description,
        embedding=predicted_canonical.embedding,
        usage_count=predicted_canonical.usage_count,
        created_at=predicted_canonical.created_at,
        params_json=predicted_canonical.params_json,
        source_tsx=predicted_canonical.source_tsx,
    )
    to_merge_mc = MergeCandidate(
        id=predicted_to_merge.id,
        kind=predicted_to_merge.kind,
        primitive_id=predicted_to_merge.primitive_id,
        mode=predicted_to_merge.mode,
        description=predicted_to_merge.description,
        embedding=predicted_to_merge.embedding,
        usage_count=predicted_to_merge.usage_count,
        created_at=predicted_to_merge.created_at,
        params_json=predicted_to_merge.params_json,
        source_tsx=predicted_to_merge.source_tsx,
    )
    cluster_widgets = [canonical_mc, to_merge_mc]
    decision = _build_merge_decision_for_cluster(cluster_widgets, canonical_mc)
    dynamic_llm.set_response_factory(lambda _: decision)

    report, _, _ = await _run_normalizer(
        session_factory,
        dry_run=False,
        llm=dynamic_llm,
    )

    assert report.merged == 1
    assert report.planned_merged == 1

    # AFTER merge: WidgetSearch should NOT return the merged widget
    async with session_factory() as session:
        search = WidgetSearch(WidgetRepository(session))
        results_after = await search.search(predicted_canonical.embedding, limit=10)
        result_ids_after = {r.id for r in results_after}

    assert canonical_id in result_ids_after, "Canonical widget should still be in search"
    assert to_merge_id not in result_ids_after, "Merged widget should NOT be in search"

    # AFTER merge: exactly one widget is canonical (active, canonical_id=None),
    # the other is merged (status=merged, canonical_id=canonical_id)
    async with session_factory() as session:
        canonical_check = await session.get(Widget, canonical_id)
        merged_check = await session.get(Widget, to_merge_id)

    assert canonical_check is not None
    assert merged_check is not None

    # One is active with canonical_id=None, the other is merged with canonical_id set
    statuses = {canonical_check.status, merged_check.status}
    assert "active" in statuses
    assert "merged" in statuses

    canonical_widget = canonical_check if canonical_check.status == "active" else merged_check
    merged_widget = merged_check if merged_check.status == "merged" else canonical_check

    assert canonical_widget.canonical_id is None
    assert merged_widget.status == "merged"
    assert merged_widget.canonical_id == canonical_widget.id

    # AFTER merge: PartQueryService should STILL render the page with the slot,
    # referencing the merged widget, but with the same primitive_id/mode/params
    # because WidgetRepository.get_many returns widgets regardless of status
    slot_after = await _get_part_widget_slot(session_factory, bob_id, part_id)

    assert slot_after is not None, "Widget slot should still be present after merge"

    # The slot should still have the same primitive_id/mode/params as before
    assert slot_after.get("primitive_id") == "key-terms"
    assert slot_after.get("mode") == "single"
    assert slot_after.get("params") == expected_params_dict
