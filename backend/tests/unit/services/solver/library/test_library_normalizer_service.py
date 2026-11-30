"""Unit tests for LibraryNormalizer (story 2.8)."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.widgets.statuses import WidgetKind
from src.app.core.settings.normalizer import NormalizerSettings
from src.app.exceptions.llm import LLMSchemaError
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.services.solver.library.library_normalizer import LibraryNormalizer
from src.app.services.solver.library.prompts import MergeDecision, MergeGroup
from tests.support.fakes.db.session import FakeSession
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector

pytestmark = pytest.mark.unit


class _FakeWidgetLibraryRepository:
    """In-memory fake for WidgetLibraryRepository used in unit tests."""

    def __init__(self, widgets: list[MergeCandidate]) -> None:
        self._widgets = {w.id: w for w in widgets}
        self.marked_merged: list[tuple[list[UUID], UUID]] = []
        self.copied_descriptions: list[tuple[list[UUID], UUID]] = []
        self.locked_ids: set[UUID] = set()

    async def list_active_with_main_embedding(self) -> list[MergeCandidate]:
        return list(self._widgets.values())

    async def lock_active(self, widget_ids: list[UUID]) -> set[UUID]:
        self.locked_ids.update(widget_ids)
        # All widgets are "active" in our fake unless we override
        return set(widget_ids)

    async def mark_merged(self, widget_ids: list[UUID], *, canonical_id: UUID) -> None:
        self.marked_merged.append((widget_ids, canonical_id))

    async def copy_search_descriptions(self, *, from_ids: list[UUID], to_id: UUID) -> int:
        self.copied_descriptions.append((from_ids, to_id))
        return len(from_ids)


def _make_library_widget(
    *,
    wid: UUID | None = None,
    kind: WidgetKind = WidgetKind.CONFIG,
    primitive_id: str | None = "three-frame",
    mode: str | None = "watch",
    description: str = "A widget",
    usage_count: int = 5,
    created_at: datetime | None = None,
    params_json: str | None = '{"key": "value"}',
    source_tsx: str | None = None,
) -> MergeCandidate:
    """Create a MergeCandidate with sensible defaults."""
    return MergeCandidate(
        id=wid or uuid4(),
        kind=kind,
        primitive_id=primitive_id,
        mode=mode,
        description=description,
        embedding=[0.1, 0.2, 0.3],
        usage_count=usage_count,
        created_at=created_at or datetime(2026, 1, 1, tzinfo=UTC),
        params_json=params_json,
        source_tsx=source_tsx,
    )


def _build_normalizer(
    *,
    widgets: list[MergeCandidate],
    llm: LLMClient | None = None,
    settings: NormalizerSettings | None = None,
    metrics: RecordingMetricsCollector | None = None,
    decisions: DecisionLog | None = None,
    session_factory: Callable[[], FakeSession] | None = None,
    repo_factory: Callable[[FakeSession], _FakeWidgetLibraryRepository] | None = None,
) -> tuple[LibraryNormalizer, _FakeWidgetLibraryRepository, FakeSession, RecordingMetricsCollector]:
    """Build a LibraryNormalizer with fakes for unit testing."""
    session = FakeSession()
    repo = _FakeWidgetLibraryRepository(widgets)

    if session_factory is None:

        def session_factory() -> FakeSession:
            return session

    if repo_factory is None:

        def repo_factory(s: FakeSession) -> _FakeWidgetLibraryRepository:
            return repo

    if settings is None:
        settings = NormalizerSettings(similarity=0.9, max_group_size=3000, dry_run=True)
    if metrics is None:
        metrics = RecordingMetricsCollector()
    if decisions is None:
        decisions = DecisionLog(metrics=metrics)
    if llm is None:
        llm = FakeLLMClient()

    # Cast to satisfy type checker: our fakes implement the required interfaces
    normalizer = LibraryNormalizer(
        session_factory=cast(async_sessionmaker[AsyncSession], session_factory),
        repository_factory=cast(Callable[[AsyncSession], WidgetLibraryRepository], repo_factory),
        llm=llm,
        settings=settings,
        metrics=metrics,
        decisions=decisions,
    )
    return normalizer, repo, session, metrics


class TestLibraryNormalizer:
    """Unit tests for LibraryNormalizer.run()."""

    async def test_cluster_of_four_model_returns_two_groups(self, caplog: pytest.LogCaptureFixture) -> None:
        """Cluster of 4 -> model returns group of 2 + 2 rejected -> only 2 merged.

        Canonical is the one with highest usage_count.
        """
        w1 = _make_library_widget(wid=uuid4(), usage_count=10, description="Widget 1")
        w2 = _make_library_widget(wid=uuid4(), usage_count=5, description="Widget 2")
        w3 = _make_library_widget(wid=uuid4(), usage_count=3, description="Widget 3")
        w4 = _make_library_widget(wid=uuid4(), usage_count=1, description="Widget 4")

        # Model returns: group(w1, w2) + rejected(w3, w4)
        decision = MergeDecision(
            groups=[
                MergeGroup(
                    widget_ids=[str(w1.id), str(w2.id)],
                    reason="Same concept, only parameters differ",
                ),
            ],
            rejected_ids=[str(w3.id), str(w4.id)],
        )

        llm = FakeLLMClient(structured=[decision])
        normalizer, repo, _session, metrics = _build_normalizer(
            widgets=[w1, w2, w3, w4], llm=llm, settings=NormalizerSettings(dry_run=False)
        )

        # Set up caplog BEFORE run
        caplog.set_level(logging.INFO, logger="grasp.decisions")

        report = await normalizer.run()

        assert report.clusters_found == 1
        assert report.merged == 1  # w2 merged into w1
        assert report.planned_merged == 1  # model confirmed 1 widget for merging
        assert report.rejected == 2  # w3, w4
        assert report.errors == 0

        # Check repo calls (dry_run=False)
        assert len(repo.marked_merged) == 1
        marked_ids, canonical_id = repo.marked_merged[0]
        assert canonical_id == w1.id  # Highest usage_count
        assert set(marked_ids) == {w2.id}

        # Check DecisionLog calls via metrics collector
        merge_counters = metrics.counters_named("library.merges")
        assert len(merge_counters) == 2  # one for merge, one for rejected
        merge_counter = next(c for c in merge_counters if c.labels.get("outcome") == "merged")
        rejected_counter = next(c for c in merge_counters if c.labels.get("outcome") == "rejected")
        assert merge_counter.by == 1
        assert rejected_counter.by == 1

        # caplog doesn't capture grasp.decisions logger due to propagation setup;
        # metrics already verified the decision log entries above

    async def test_widgets_different_primitive_id_not_merged(self) -> None:
        """Widgets with different primitive_id or mode never reach LLM."""
        w1 = _make_library_widget(primitive_id="prim1", mode="watch", usage_count=10)
        w2 = _make_library_widget(primitive_id="prim2", mode="watch", usage_count=5)  # Different primitive
        w3 = _make_library_widget(primitive_id="prim1", mode="edit", usage_count=3)  # Different mode

        # No LLM calls expected
        llm = FakeLLMClient(structured=[])
        normalizer, _repo, _, _ = _build_normalizer(widgets=[w1, w2, w3], llm=llm)

        report = await normalizer.run()

        # Each widget in its own group (size 1), no clusters
        assert report.clusters_found == 0
        assert report.merged == 0
        assert report.planned_merged == 0
        assert report.rejected == 0
        assert llm.requests == []  # LLM never called

    async def test_group_exceeds_max_group_size_skipped(self, caplog: pytest.LogCaptureFixture) -> None:
        """Group larger than max_group_size is skipped with warning."""
        # Create 5 widgets in same group, set max_group_size=3
        widgets = [_make_library_widget(wid=uuid4(), usage_count=i, description=f"Widget {i}") for i in range(5)]

        settings = NormalizerSettings(similarity=0.9, max_group_size=3, dry_run=True)
        llm = FakeLLMClient(structured=[])
        normalizer, _repo, _, _ = _build_normalizer(widgets=widgets, llm=llm, settings=settings)

        report = await normalizer.run()

        assert report.skipped_groups == 1
        assert report.clusters_found == 0
        assert llm.requests == []
        # Warning log should be present
        warning_logs = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert any("exceeds max_group_size" in r.message for r in warning_logs)

    async def test_dry_run_true_no_db_writes_but_decision_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        """dry_run=True -> merged=0, planned_merged=1, no mark_merged/copy_search_descriptions, but decision logged."""
        w1 = _make_library_widget(wid=uuid4(), usage_count=10)
        w2 = _make_library_widget(wid=uuid4(), usage_count=5)

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w1.id), str(w2.id)], reason="Same")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision])
        normalizer, repo, _, metrics = _build_normalizer(
            widgets=[w1, w2], llm=llm, settings=NormalizerSettings(dry_run=True)
        )

        await normalizer.run()

        # No DB writes
        assert repo.marked_merged == []
        assert repo.copied_descriptions == []

        # Decision logged - check via metrics
        merge_counters = metrics.counters_named("library.merges")
        assert len(merge_counters) == 1
        assert merge_counters[0].labels.get("outcome") == "merged"
        assert merge_counters[0].by == 1

        # caplog doesn't capture grasp.decisions logger due to propagation setup;
        # metrics already verified the decision log entry above

    @pytest.mark.parametrize("include_all_inputs", [False, True])
    async def test_invalid_partition_discards_all_decisions(
        self, caplog: pytest.LogCaptureFixture, include_all_inputs: bool
    ) -> None:
        w1 = _make_library_widget(usage_count=10)
        w2 = _make_library_widget(usage_count=5)
        w3 = _make_library_widget(usage_count=3)
        marker = "SYNTHETIC_MODEL_RESPONSE_TEXT"
        rejected_ids = [str(w3.id), marker] if include_all_inputs else []
        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w1.id), str(w2.id)], reason="Same")],
            rejected_ids=rejected_ids,
        )
        llm = FakeLLMClient(structured=[decision])
        normalizer, repo, _, metrics = _build_normalizer(
            widgets=[w1, w2, w3], llm=llm, settings=NormalizerSettings(dry_run=False)
        )

        report = await normalizer.run()

        assert report.errors == 1
        assert report.merged == report.planned_merged == report.rejected == 0
        assert not repo.marked_merged
        assert not repo.copied_descriptions
        assert not metrics.counters_named("library.merges")
        assert "Model returned an invalid merge partition" in caplog.text
        expected_counts = "missing=0, unexpected=1" if include_all_inputs else "missing=1, unexpected=0"
        assert expected_counts in caplog.text
        assert marker not in caplog.text

    async def test_schema_failure_logs_neither_model_output_nor_traceback(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        marker = "SYNTHETIC_MODEL_RESPONSE_TEXT"
        error = LLMSchemaError(marker, raw_output=marker)
        error.__cause__ = ValueError(marker)
        llm = FakeLLMClient(structured=[error, error])
        normalizer, repo, _, metrics = _build_normalizer(
            widgets=[_make_library_widget(), _make_library_widget()],
            llm=llm,
            settings=NormalizerSettings(dry_run=False),
        )

        report = await normalizer.run()

        assert report.errors == 1 and report.merged == 0
        assert len(llm.requests) == 2
        assert not repo.marked_merged
        assert not metrics.counters_named("library.merges")
        (warning,) = [record for record in caplog.records if record.levelno == logging.WARNING]
        assert warning.getMessage() == "Merge confirmation failed: error_type=LLMSchemaError, chunk_size=2"
        assert warning.exc_info is None
        assert marker not in caplog.text

    async def test_duration_histogram_recorded(self) -> None:
        """Histogram of duration is observed with correct name and buckets."""
        w1 = _make_library_widget(wid=uuid4(), usage_count=10)
        w2 = _make_library_widget(wid=uuid4(), usage_count=5)

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w1.id), str(w2.id)], reason="Same")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision])
        metrics = RecordingMetricsCollector()
        normalizer, _, _, metrics = _build_normalizer(widgets=[w1, w2], llm=llm, metrics=metrics)

        await normalizer.run()

        histograms = metrics.histograms_named("library.normalize.duration_seconds")
        assert len(histograms) == 1
        assert histograms[0].value > 0
        assert histograms[0].name == "library.normalize.duration_seconds"
        assert histograms[0].buckets == (1, 5, 15, 30, 60, 120, 300, 600)

    async def test_canonical_selection_priority(
        self,
    ) -> None:
        """Canonical: higher usage_count wins."""
        # Different usage_count -> higher wins
        w1 = _make_library_widget(wid=uuid4(), usage_count=10)
        w2 = _make_library_widget(wid=uuid4(), usage_count=5)

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w1.id), str(w2.id)], reason="Same")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision])
        normalizer, repo, _, _ = _build_normalizer(
            widgets=[w1, w2], llm=llm, settings=NormalizerSettings(dry_run=False)
        )

        await normalizer.run()

        _, canonical_id = repo.marked_merged[0]
        assert canonical_id == w1.id  # Higher usage_count wins

    async def test_canonical_selection_same_kind_earlier_created_at(self) -> None:
        """Same usage_count and kind -> earlier created_at wins."""
        w1 = _make_library_widget(wid=uuid4(), usage_count=10, created_at=datetime(2026, 1, 1, tzinfo=UTC))
        w2 = _make_library_widget(wid=uuid4(), usage_count=10, created_at=datetime(2026, 1, 2, tzinfo=UTC))

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w1.id), str(w2.id)], reason="Same")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision])
        normalizer, repo, _, _ = _build_normalizer(
            widgets=[w1, w2], llm=llm, settings=NormalizerSettings(dry_run=False)
        )

        await normalizer.run()

        _, canonical_id = repo.marked_merged[0]
        assert canonical_id == w1.id  # Earlier created_at wins

    async def test_llm_error_isolated_per_chunk(self) -> None:
        """LLM error on one chunk -> warning + continue, error counted, NO rejected from failed chunk."""
        # Create 10 widgets to force 2 chunks (8 + 2)
        widgets = [_make_library_widget(wid=uuid4(), usage_count=10 - i, description=f"Widget {i}") for i in range(10)]

        # First chunk (8 widgets) succeeds, second chunk (2 widgets) fails
        decision1 = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w.id) for w in widgets[:8]], reason="Same")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision1, ValueError("LLM timeout")])
        normalizer, repo, _, metrics = _build_normalizer(
            widgets=widgets, llm=llm, settings=NormalizerSettings(dry_run=False)
        )

        report = await normalizer.run()

        # First chunk: 8 widgets -> 7 merged into 1 canonical
        # Second chunk: LLM error -> 0 merged, 0 rejected (not counted as rejected), 1 error
        assert report.merged == 7
        assert report.planned_merged == 7  # only from successful chunk
        assert report.rejected == 0  # failed chunk does NOT produce rejected
        assert report.errors == 1

        # First merge happened
        assert len(repo.marked_merged) == 1

        # Metrics: only 1 merge outcome, no rejected from error
        merge_counters = metrics.counters_named("library.merges")
        assert len(merge_counters) == 1
        assert merge_counters[0].labels.get("outcome") == "merged"
        assert merge_counters[0].by == 1

    async def test_chunk_size_limit_eight(self) -> None:
        """Clusters larger than 8 are split into multiple chunks."""
        # Create 10 widgets in one cluster
        widgets = [_make_library_widget(wid=uuid4(), usage_count=10 - i, description=f"Widget {i}") for i in range(10)]

        # Model returns all merged for each chunk
        decisions = []
        for i in range(0, 10, 8):
            chunk = widgets[i : i + 8]
            decisions.append(
                MergeDecision(
                    groups=[
                        MergeGroup(
                            widget_ids=[str(w.id) for w in chunk],
                            reason="Same",
                        )
                    ],
                    rejected_ids=[],
                )
            )

        llm = FakeLLMClient(structured=decisions)
        normalizer, _repo, _, _ = _build_normalizer(widgets=widgets, llm=llm)

        await normalizer.run()

        # Two chunks: 8 + 2, both call LLM (min 2 for merge)
        assert len(llm.requests) == 2

    async def test_single_widget_no_cluster(self) -> None:
        """Single widget produces no clusters, no LLM call."""
        w1 = _make_library_widget(wid=uuid4())
        llm = FakeLLMClient(structured=[])
        normalizer, _, _, _ = _build_normalizer(widgets=[w1], llm=llm)

        report = await normalizer.run()

        assert report.clusters_found == 0
        assert report.merged == 0
        assert report.planned_merged == 0
        assert report.rejected == 0
        assert llm.requests == []

    async def test_empty_input(self) -> None:
        """Empty input produces empty report."""
        llm = FakeLLMClient(structured=[])
        normalizer, _, _, _ = _build_normalizer(widgets=[], llm=llm)

        report = await normalizer.run()

        assert report.clusters_found == 0
        assert report.merged == 0
        assert report.planned_merged == 0
        assert report.rejected == 0
        assert report.skipped_groups == 0
        assert report.errors == 0
        assert report.duration_ms >= 0

    async def test_canonical_excluded_before_merge(self) -> None:
        """If canonical is excluded before merge, merge is aborted (0 merged, planned=1)."""
        w1 = _make_library_widget(wid=uuid4(), usage_count=10)
        w2 = _make_library_widget(wid=uuid4(), usage_count=5)

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w1.id), str(w2.id)], reason="Same")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision])

        # Custom repo where lock_active returns only w2 (canonical w1 excluded)
        class ExcludingRepo(_FakeWidgetLibraryRepository):
            async def lock_active(self, widget_ids: list[UUID]) -> set[UUID]:
                # Only w2 is active, w1 is excluded
                return {w2.id} if w2.id in widget_ids else set()

        session = FakeSession()
        repo = ExcludingRepo([w1, w2])

        def session_factory() -> FakeSession:
            return session

        def repo_factory(s: FakeSession) -> _FakeWidgetLibraryRepository:
            return repo

        metrics = RecordingMetricsCollector()
        normalizer = LibraryNormalizer(
            session_factory=cast(async_sessionmaker[AsyncSession], session_factory),
            repository_factory=cast(Callable[[AsyncSession], WidgetLibraryRepository], repo_factory),
            llm=llm,
            settings=NormalizerSettings(dry_run=False),
            metrics=metrics,
            decisions=DecisionLog(metrics=metrics),
        )

        report = await normalizer.run()

        # Canonical was excluded, merge aborted
        assert report.merged == 0
        assert report.planned_merged == 1  # model confirmed, but couldn't execute
        assert report.rejected == 0
        assert report.errors == 0
        assert repo.marked_merged == []
        assert not metrics.counters_named("library.merges")

    async def test_clustering_error_does_not_crash_run(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Clustering error on one group -> error counted, other group processed normally.

        Creates two groups (different primitive_id). First group's clustering
        raises RuntimeError; second group clusters normally and is merged via LLM.
        Verifies: errors=1, LLM not called for failed group, no DB writes for
        failed group, second group merged, error logged at ERROR level.
        """
        # Group 1: primitive_id="prim_fail" - clustering will fail
        w1 = _make_library_widget(wid=uuid4(), primitive_id="prim_fail", mode="watch", usage_count=10)
        w2 = _make_library_widget(wid=uuid4(), primitive_id="prim_fail", mode="watch", usage_count=5)
        # Group 2: primitive_id="prim_ok" - clustering succeeds, LLM merges
        w3 = _make_library_widget(wid=uuid4(), primitive_id="prim_ok", mode="watch", usage_count=8)
        w4 = _make_library_widget(wid=uuid4(), primitive_id="prim_ok", mode="watch", usage_count=3)

        # LLM decision for group 2: merge w3 (canonical) + w4
        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(w3.id), str(w4.id)], reason="Same concept")],
            rejected_ids=[],
        )
        llm = FakeLLMClient(structured=[decision])

        # Capture original clustering function
        from src.app.services.solver.library import clustering as clustering_module

        original_cluster = clustering_module.cluster_by_similarity

        def failing_cluster(ids: list[UUID], vectors: list[list[float]], *, threshold: float) -> list[list[UUID]]:
            # Fail only for group 1 (ids containing w1 or w2)
            ids_set = set(ids)
            if w1.id in ids_set or w2.id in ids_set:
                raise RuntimeError("Clustering failed for test")
            return original_cluster(ids, vectors, threshold=threshold)

        # Patch where it's used in library_normalizer
        monkeypatch.setattr(
            "src.app.services.solver.library.library_normalizer.cluster_by_similarity",
            failing_cluster,
        )

        normalizer, repo, _session, _metrics = _build_normalizer(
            widgets=[w1, w2, w3, w4],
            llm=llm,
            settings=NormalizerSettings(dry_run=False),
        )

        caplog.set_level(logging.ERROR, logger="src.app.services.solver.library.library_normalizer")

        report = await normalizer.run()

        # One clustering error counted
        assert report.errors == 1
        # Group 2: one cluster found, two widgets -> one merged (w4 into w3)
        assert report.clusters_found == 1
        assert report.merged == 1
        assert report.planned_merged == 1
        assert report.rejected == 0
        assert report.skipped_groups == 0

        # LLM called exactly once (only for group 2)
        assert len(llm.requests) == 1

        # DB writes only for group 2
        assert len(repo.marked_merged) == 1
        marked_ids, canonical_id = repo.marked_merged[0]
        assert canonical_id == w3.id
        assert set(marked_ids) == {w4.id}

        # Error log present
        error_logs = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert any("Clustering failed for group" in r.message for r in error_logs)
        # The exception message appears in the formatted traceback (exc_text)
        assert any("Clustering failed for test" in (r.exc_text or "") for r in error_logs)
