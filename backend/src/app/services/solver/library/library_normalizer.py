"""Library normalizer service (story 2.8).

Weekly batch job that finds and merges duplicate widgets in the library.
Uses vector clustering + LLM confirmation to safely consolidate widgets.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from anyio import to_thread
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.llm.llm_message import LLMMessage
from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.system_block import SystemBlock
from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.widgets.statuses import WidgetKind
from src.app.core.settings.normalizer import NormalizerSettings
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.interfaces.observability.metrics_collector import MetricsCollector
from src.app.llm.structured import call_structured
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.services.solver.library.clustering import cluster_by_similarity, group_by_key
from src.app.services.solver.library.prompts import (
    MERGE_SYSTEM_PROMPT,
    MergeDecision,
    build_merge_user,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NormalizationReport:
    """Result of a library normalization run.

    Attributes:
        clusters_found: Total number of clusters (size >= 2) discovered across all groups.
        merged: Number of widgets successfully merged (non-canonical participants).
            In dry-run mode this is always 0.
        planned_merged: Number of widgets the model confirmed for merging
            (all group members except canonical), regardless of dry-run or
            whether widgets were excluded before the transaction.
        rejected: Number of widgets explicitly rejected by the model or due to
            incomplete partition. Does NOT include widgets from chunks where
            the LLM call failed.
        skipped_groups: Number of groups skipped because they exceeded max_group_size.
        errors: Number of LLM errors encountered (per-chunk isolation).
        duration_ms: Wall-clock duration of the run() call in milliseconds.
    """

    clusters_found: int
    merged: int
    planned_merged: int
    rejected: int
    skipped_groups: int
    errors: int
    duration_ms: float


class LibraryNormalizer:
    """Normalizes the widget library by merging duplicate widgets.

    Algorithm:
    1. Fetch all active widgets with main description embeddings.
    2. Group by (kind, primitive_id, mode) — widgets in different groups never merge.
    3. Skip groups larger than max_group_size (warning + skipped_groups).
    4. Within each group, cluster by cosine similarity (complete linkage, threshold).
    5. Each cluster (size >= 2) is sorted by usage_count desc and chunked into max 8.
    6. For each chunk, call LLM (purpose="merge_confirm") to partition into merge groups + rejected.
    7. Verify completeness of model's partition; missing ids go to rejected (warning).
    8. For each merge group: pick canonical (max usage_count, then kind=CONFIG, then earliest created_at).
    9. Record decision via DecisionLog.library_merge; if not dry_run, persist in separate transaction.
    """

    _CHUNK_SIZE = 8

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        repository_factory: Callable[[AsyncSession], WidgetLibraryRepository],
        llm: LLMClient,
        settings: NormalizerSettings,
        metrics: MetricsCollector,
        decisions: DecisionLog,
    ) -> None:
        self._session_factory = session_factory
        self._repository_factory = repository_factory
        self._llm = llm
        self._settings = settings
        self._metrics = metrics
        self._decisions = decisions

    async def run(self) -> NormalizationReport:
        """Execute one normalization pass.

        Returns:
            NormalizationReport with counts and duration.
        """
        start = time.perf_counter()

        # Step 1: Fetch candidates
        async with self._session_factory() as session:
            repo = self._repository_factory(session)
            library_widgets = await repo.list_active_with_main_embedding()

        # Convert LibraryWidget -> MergeCandidate
        candidates: list[MergeCandidate] = [
            MergeCandidate(
                id=w.id,
                kind=w.kind,
                primitive_id=w.primitive_id,
                mode=w.mode,
                description=w.description,
                embedding=w.embedding,
                usage_count=w.usage_count,
                created_at=w.created_at,
                params_json=w.params_json,
                source_tsx=w.source_tsx,
            )
            for w in library_widgets
        ]

        # Step 2: Group by (kind, primitive_id, mode)
        groups = group_by_key(candidates)

        clusters_found = 0
        merged = 0
        planned_merged = 0
        rejected = 0
        skipped_groups = 0
        errors = 0

        # Step 3-8: Process each group
        for group_key, group_widgets in groups.items():
            if len(group_widgets) > self._settings.max_group_size:
                logger.warning(
                    "Group %s exceeds max_group_size (%d > %d), skipping",
                    group_key,
                    len(group_widgets),
                    self._settings.max_group_size,
                )
                skipped_groups += 1
                continue

            if len(group_widgets) < 2:
                continue

            # Step 4: Cluster by similarity
            ids = [w.id for w in group_widgets]
            vectors = [w.embedding for w in group_widgets]

            try:
                clusters = await to_thread.run_sync(
                    partial(cluster_by_similarity, ids, vectors, threshold=self._settings.similarity)
                )
            except Exception as exc:
                logger.exception("Clustering failed for group %s", group_key, exc_info=exc)
                errors += 1
                continue

            clusters_found += len(clusters)

            # Step 5-7: Process each cluster
            for cluster in clusters:
                cluster_widgets = [w for w in group_widgets if w.id in cluster]
                # Sort by usage_count desc (tie-breaker handled by canonical selection)
                cluster_widgets.sort(key=lambda w: w.usage_count, reverse=True)

                # Chunk into max 8
                for i in range(0, len(cluster_widgets), self._CHUNK_SIZE):
                    chunk = cluster_widgets[i : i + self._CHUNK_SIZE]
                    if len(chunk) < 2:
                        continue

                    chunk_merged, chunk_planned, chunk_rejected, chunk_errors = await self._process_chunk(chunk)
                    merged += chunk_merged
                    planned_merged += chunk_planned
                    rejected += chunk_rejected
                    errors += chunk_errors

        duration_seconds = time.perf_counter() - start
        duration_ms = duration_seconds * 1000

        # Record duration histogram (seconds, per repo convention)
        self._metrics.observe_histogram(
            "library.normalize.duration_seconds",
            duration_seconds,
            buckets=(1, 5, 15, 30, 60, 120, 300, 600),
        )

        logger.info(
            "Library normalization complete",
            extra={
                "clusters_found": clusters_found,
                "merged": merged,
                "planned_merged": planned_merged,
                "rejected": rejected,
                "skipped_groups": skipped_groups,
                "errors": errors,
                "duration_ms": round(duration_ms, 2),
            },
        )

        return NormalizationReport(
            clusters_found=clusters_found,
            merged=merged,
            planned_merged=planned_merged,
            rejected=rejected,
            skipped_groups=skipped_groups,
            errors=errors,
            duration_ms=duration_ms,
        )

    async def _process_chunk(self, chunk: list[MergeCandidate]) -> tuple[int, int, int, int]:
        """Process a single chunk through the LLM and merge confirmed groups.

        Returns:
            Tuple of (merged_count, planned_merged_count, rejected_count, error_count).
        """
        expected_ids = {str(w.id) for w in chunk}

        # Build LLM request
        request = LLMRequest(
            purpose="merge_confirm",
            system=(SystemBlock(MERGE_SYSTEM_PROMPT, cache=True),),
            messages=(LLMMessage(role="user", content=build_merge_user(chunk)),),
        )

        # Call structured LLM
        try:
            decision: MergeDecision = await call_structured(self._llm, request, MergeDecision)
        except Exception as exc:
            logger.warning(
                "LLM error for chunk %s: %s",
                [str(w.id) for w in chunk],
                exc,
                exc_info=True,
            )
            # LLM error: isolate per chunk, do NOT write to decision log.
            # A failed LLM call is not a model rejection; we only count it in errors
            # and continue with the next chunk. The widgets in this chunk are
            # not recorded as merged or rejected — they will be retried on the
            # next normalization run.
            return 0, 0, 0, 1

        # Step 6: Check completeness
        missing = decision.missing_ids(expected_ids)
        if missing:
            logger.warning(
                "Model omitted ids from partition: %s (chunk: %s)",
                missing,
                expected_ids,
            )
            # Treat missing as rejected
            for wid in missing:
                decision.rejected_ids.append(wid)

        # Step 7: Log rejected (only actual model rejections, not LLM errors)
        if decision.rejected_ids:
            self._decisions.library_merge(
                canonical_id=None,
                merged_ids=[],
                rejected_ids=decision.rejected_ids,
                reason="not interchangeable",
                dry_run=self._settings.dry_run,
            )

        # Step 8: Process merge groups
        merged_count = 0
        planned_count = 0
        for group in decision.groups:
            group_widgets = [w for w in chunk if str(w.id) in group.widget_ids]
            if len(group_widgets) >= 2:
                planned_count += len(group_widgets) - 1  # all except canonical
                actually_merged = await self._merge(group_widgets, group.reason)
                merged_count += actually_merged

        rejected_count = len(decision.rejected_ids)
        return merged_count, planned_count, rejected_count, 0

    def _select_canonical(self, widgets: list[MergeCandidate]) -> MergeCandidate:
        """Select the canonical widget from a merge group.

        Deterministic rule:
        1. Higher usage_count wins
        2. Tie: kind=CONFIG wins over CODE
        3. Tie: earlier created_at wins
        """
        return min(
            widgets,
            key=lambda w: (
                -w.usage_count,
                w.kind != WidgetKind.CONFIG,  # False (0) for CONFIG comes first
                w.created_at,
            ),
        )

    async def _merge(self, widgets: list[MergeCandidate], reason: str) -> int:
        """Merge a group of widgets into the canonical one.

        Args:
            widgets: At least 2 widgets to merge.
            reason: Human-readable reason from the model.

        Returns:
            Number of widgets actually merged (0 in dry-run, 0 if canonical
            no longer active, len(to_merge) otherwise).
        """
        canonical = self._select_canonical(widgets)
        merged_ids = [w.id for w in widgets if w.id != canonical.id]

        # ALWAYS record decision first
        self._decisions.library_merge(
            canonical_id=str(canonical.id),
            merged_ids=[str(mid) for mid in merged_ids],
            rejected_ids=[],
            reason=reason,
            dry_run=self._settings.dry_run,
        )

        if self._settings.dry_run:
            return 0

        # Separate transaction per subgroup
        async with self._session_factory() as session, session.begin():
            repo = self._repository_factory(session)

            # Lock canonical + merged candidates (SELECT ... FOR UPDATE)
            all_ids = [canonical.id, *merged_ids]
            active_ids = await repo.lock_active(all_ids)

            # If canonical is not active, abort this merge
            if canonical.id not in active_ids:
                logger.info(
                    "Canonical widget %s no longer active, aborting merge",
                    canonical.id,
                )
                return 0

            # Only merge those that are still active
            to_merge = [mid for mid in merged_ids if mid in active_ids]
            if not to_merge:
                return 0

            await repo.mark_merged(to_merge, canonical_id=canonical.id)
            await repo.move_descriptions(from_ids=to_merge, to_id=canonical.id)

        return len(to_merge)
