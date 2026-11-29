"""Common helpers for library normalization acceptance tests."""

import asyncio
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import numpy as np
import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.structured_response import StructuredResponse
from src.app.contracts.llm.token_usage import TokenUsage
from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.widgets import WidgetKind
from src.app.core.settings.normalizer import NormalizerSettings
from src.app.models.document import Document
from src.app.models.document_part import DocumentPart
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_library_repository import LibraryWidget, WidgetLibraryRepository
from src.app.seed.dev_seed import BOB_EMAIL, seed_dev
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.library.clustering import cluster_by_similarity, group_by_key
from src.app.services.solver.library.library_normalizer import LibraryNormalizer
from src.app.services.solver.library.prompts import MergeDecision, MergeGroup
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient
from tests.support.types import SessionFactory


@dataclass(frozen=True, slots=True)
class ClusterInfo:
    """Information about a discovered cluster for reporting."""

    widget_ids: list[UUID]
    kind: WidgetKind
    primitive_id: str | None
    mode: str | None
    main_descriptions: list[str]
    cosine_similarity: float
    usage_counts: dict[UUID, int]
    canonical_candidate: UUID
    canonical_reason: str


class DynamicFakeLLMClient(FakeLLMClient):
    """Fake LLM client that responds dynamically based on a factory function."""

    def __init__(self) -> None:
        super().__init__(structured=[])
        self._response_factory: Callable[[LLMRequest], BaseModel] | None = None

    def set_response_factory(self, factory: Callable[[LLMRequest], BaseModel]) -> None:
        self._response_factory = factory

    async def complete_structured[T: BaseModel](
        self,
        request: LLMRequest,
        schema: type[T],
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        if self._response_factory:
            response = self._response_factory(request)
            if isinstance(response, BaseException):
                raise response
            if not isinstance(response, schema):
                raise AssertionError(f"Response type {type(response)} != {schema}")
            usage = TokenUsage(input_tokens=0, output_tokens=0)
            return StructuredResponse(value=response, usage=usage)
        raise AssertionError("No response factory set")


async def _snapshot_widgets(session: AsyncSession) -> dict[UUID, dict[str, Any]]:
    """Snapshot widget states for comparison."""
    result: dict[UUID, dict[str, Any]] = {}
    widgets = (await session.scalars(select(Widget))).all()
    for w in widgets:
        result[w.id] = {
            "status": w.status,
            "canonical_id": w.canonical_id,
            "kind": w.kind,
            "primitive_id": w.primitive_id,
            "mode": w.mode,
        }
    return result


async def _snapshot_descriptions(session: AsyncSession) -> dict[UUID, list[dict[str, Any]]]:
    """Snapshot widget descriptions for comparison."""
    result: dict[UUID, list[dict[str, Any]]] = {}
    descs = (await session.scalars(select(WidgetDescription))).all()
    for d in descs:
        if d.widget_id not in result:
            result[d.widget_id] = []
        result[d.widget_id].append(
            {
                "text": d.text,
                "is_paraphrase": d.is_paraphrase,
                "embedding": d.embedding,
            }
        )
    return result


async def _seed_library(
    session_factory: SessionFactory,
    ledger: QuotaLedger,
    *,
    fake_embeddings: bool = True,
) -> str:
    """Seed the dev library with fake embeddings."""
    storage = FakeObjectStorageClient()
    return await seed_dev(
        session_factory,
        password="seed-test-password",
        ledger=ledger,
        storage=storage,
        fake_embeddings=fake_embeddings,
    )


def _build_merge_decision_for_cluster(
    cluster_widgets: Sequence[MergeCandidate],
    canonical: MergeCandidate,
) -> MergeDecision:
    """Build a merge decision that confirms the cluster with the given canonical."""
    other_ids = [str(w.id) for w in cluster_widgets if w.id != canonical.id]
    return MergeDecision(
        groups=[MergeGroup(widget_ids=[str(canonical.id), *other_ids], reason="Same widget concept")],
        rejected_ids=[],
    )


async def _run_normalizer(
    session_factory: SessionFactory,
    *,
    dry_run: bool,
    llm: DynamicFakeLLMClient,
    similarity: float = 0.9,
    max_group_size: int = 3000,
) -> tuple[Any, RecordingMetricsCollector, DecisionLog]:
    """Run the normalizer with given settings and return report, metrics, decisions."""
    metrics = RecordingMetricsCollector()
    decisions = DecisionLog(metrics=metrics)
    settings = NormalizerSettings(similarity=similarity, max_group_size=max_group_size, dry_run=dry_run)

    normalizer = LibraryNormalizer(
        session_factory=session_factory,
        repository_factory=WidgetLibraryRepository,
        llm=llm,
        settings=settings,
        metrics=metrics,
        decisions=decisions,
    )

    report = await normalizer.run()
    return report, metrics, decisions


def _compute_cosine_similarity(emb1: list[float], emb2: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    a = np.array(emb1, dtype=np.float32)
    b = np.array(emb2, dtype=np.float32)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


async def _analyze_seed_clusters(
    session_factory: SessionFactory,
) -> list[ClusterInfo]:
    """Analyze the seed library for clusters that would be found at similarity=0.9."""
    async with session_factory() as session:
        repo = WidgetLibraryRepository(session)
        library_widgets = await repo.list_active_with_main_embedding()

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
    groups = group_by_key(candidates)

    clusters_info: list[ClusterInfo] = []

    for group_key, group_widgets in groups.items():
        if len(group_widgets) < 2:
            continue

        ids = [w.id for w in group_widgets]
        vectors = [w.embedding for w in group_widgets]

        clusters = cluster_by_similarity(ids, vectors, threshold=0.9)

        for cluster in clusters:
            cluster_widgets = [w for w in group_widgets if w.id in cluster]
            cluster_widgets.sort(key=lambda w: w.usage_count, reverse=True)

            canonical = min(
                cluster_widgets,
                key=lambda w: (
                    -w.usage_count,
                    w.kind != WidgetKind.CONFIG,
                    w.created_at,
                ),
            )

            async with session_factory() as session:
                desc_repo = WidgetDescriptionRepository(session)
                main_descriptions = []
                for w in cluster_widgets:
                    descs = await desc_repo.list_by_widget(w.id)
                    main_desc = next((d for d in descs if not d.is_paraphrase), None)
                    if main_desc:
                        main_descriptions.append(main_desc.text)

            similarity = 0.0
            if len(cluster_widgets) >= 2:
                similarity = _compute_cosine_similarity(
                    cluster_widgets[0].embedding,
                    cluster_widgets[1].embedding,
                )

            clusters_info.append(
                ClusterInfo(
                    widget_ids=[w.id for w in cluster_widgets],
                    kind=group_key.kind,
                    primitive_id=group_key.primitive_id,
                    mode=group_key.mode,
                    main_descriptions=main_descriptions,
                    cosine_similarity=similarity,
                    usage_counts={w.id: w.usage_count for w in cluster_widgets},
                    canonical_candidate=canonical.id,
                    canonical_reason=(
                        f"highest usage_count={canonical.usage_count}"
                        + ("" if canonical.kind == WidgetKind.CONFIG else " (CODE)")
                        + f", created_at={canonical.created_at.isoformat()}"
                    ),
                )
            )

    return clusters_info


async def _wait_for(
    predicate: Callable[[], Any],
    max_wait: float = 5.0,
    interval: float = 0.01,
) -> Any:
    """Poll predicate until it returns truthy or timeout expires.

    Returns the predicate's return value when truthy.
    Raises AssertionError on timeout.
    """
    deadline = time.monotonic() + max_wait
    while True:
        result = predicate()
        if asyncio.iscoroutine(result):
            result = await result
        if result:
            return result
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timeout waiting for predicate after {max_wait}s")
        await asyncio.sleep(interval)


def _get_redis_url() -> str:
    """Get Redis URL from environment variables.

    Returns the first available URL from TEST_CELERY_BROKER_URL or CELERY_BROKER_URL.
    Raises pytest.skip if neither is set.
    """
    url = os.environ.get("TEST_CELERY_BROKER_URL") or os.environ.get("CELERY_BROKER_URL")
    if not url:
        pytest.skip("Redis URL not configured: set TEST_CELERY_BROKER_URL or CELERY_BROKER_URL")
    return url


def _library_widgets_to_merge_candidates(library_widgets: Sequence[LibraryWidget]) -> list[MergeCandidate]:
    """Convert LibraryWidget objects to MergeCandidate for typing."""
    return [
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


async def _get_seed_candidates(session_factory: SessionFactory) -> list[MergeCandidate]:
    """Get seed library candidates as MergeCandidate list."""
    async with session_factory() as session:
        repo = WidgetLibraryRepository(session)
        library_widgets = await repo.list_active_with_main_embedding()
    return _library_widgets_to_merge_candidates(library_widgets)


async def _find_key_terms_pair(
    candidates: list[MergeCandidate],
) -> tuple[MergeCandidate, MergeCandidate]:
    """Find the key-terms duplicate pair from candidates.

    Returns (canonical, to_merge) where canonical is the one with smaller UUID
    (since created_at and usage_count are equal for the seeded pair).
    """
    key_terms_widgets = [
        c for c in candidates if c.kind == WidgetKind.CONFIG and c.primitive_id == "key-terms" and c.mode == "single"
    ]
    assert len(key_terms_widgets) == 2, f"Expected 2 key-terms widgets, found {len(key_terms_widgets)}"

    key_terms_widgets.sort(key=lambda w: w.id)
    return key_terms_widgets[0], key_terms_widgets[1]


async def _setup_part_with_widget_slot(
    session_factory: SessionFactory,
    bob_id: UUID,
    widget_id: UUID,
    directive_ref: str,
) -> UUID:
    """Set up a published part with a widget slot referencing the given widget.

    Returns the part_id.
    """
    async with session_factory() as session, session.begin():
        bob = await UserRepository(session).get_by_email(BOB_EMAIL)
        assert bob is not None

        doc = (
            await session.scalars(select(Document).where(Document.owner_id == bob.id, Document.status == "done"))
        ).one()
        part = (
            await session.scalars(
                select(DocumentPart).where(DocumentPart.document_id == doc.id, DocumentPart.status == "published")
            )
        ).one()

        content: dict[str, Any] = dict(part.content) if part.content else {}
        content["widgets"] = {
            "test-slot": {
                "status": "ready",
                "widget_id": str(widget_id),
                "directive_ref": directive_ref,
                "position": 0,
            }
        }
        part.content = content

        return part.id
