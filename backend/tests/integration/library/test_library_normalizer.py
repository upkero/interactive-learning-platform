"""Integration tests for LibraryNormalizer against real Postgres (story 2.8)."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.llm.llm_request import LLMRequest
from src.app.contracts.llm.structured_response import StructuredResponse
from src.app.contracts.llm.token_usage import TokenUsage
from src.app.contracts.widgets import WidgetKind
from src.app.core.settings.normalizer import NormalizerSettings
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription
from src.app.models.widget_usage import WidgetUsage
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.services.solver.library.library_normalizer import LibraryNormalizer
from src.app.services.solver.library.prompts import MergeDecision, MergeGroup
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


async def _create_widget(
    session: AsyncSession,
    *,
    kind: WidgetKind = WidgetKind.CODE,
    primitive_id: str | None = None,
    mode: str | None = None,
    params: dict[str, Any] | None = None,
    source_tsx: str | None = None,
    compiled_js: str | None = None,
    status: str = "active",
) -> Widget:
    """Create a widget directly via ORM."""
    widget = Widget(
        kind=kind.value,
        primitive_id=primitive_id,
        mode=mode,
        params=params,
        source_tsx=source_tsx,
        compiled_js=compiled_js,
        status=status,
    )
    session.add(widget)
    await session.flush()
    return widget


async def _create_description(
    session: AsyncSession,
    *,
    widget_id: UUID,
    text: str,
    is_paraphrase: bool = False,
    embedding: list[float] | None = None,
) -> WidgetDescription:
    """Create a widget description directly via ORM."""
    desc = WidgetDescription(
        widget_id=widget_id,
        text=text,
        is_paraphrase=is_paraphrase,
        embedding=embedding if embedding is not None else [0.1] * 1024,
    )
    session.add(desc)
    await session.flush()
    return desc


async def _create_usage(
    session: AsyncSession,
    *,
    part_id: UUID,
    widget_id: UUID | None,
    directive_ref: str,
    position: int = 0,
) -> WidgetUsage:
    """Create a widget usage directly via ORM."""
    usage = WidgetUsage(
        part_id=part_id,
        widget_id=widget_id,
        directive_ref=directive_ref,
        position=position,
        status="ready",
    )
    session.add(usage)
    await session.flush()
    return usage


async def _create_part(session: AsyncSession, document_id: UUID) -> UUID:
    """Create a document part and return its id."""
    from src.app.models.document_part import DocumentPart

    part = DocumentPart(
        document_id=document_id,
        index=0,
        title="Test Part",
        topic_ids=[],
        source_markdown="# Test",
        token_count=10,
        status="queued",
    )
    session.add(part)
    await session.flush()
    return part.id


async def _snapshot_widgets(session: AsyncSession) -> dict[UUID, dict[str, Any]]:
    """Snapshot widget states for comparison."""
    from sqlalchemy import select

    result = {}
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
    from sqlalchemy import select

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


class DynamicFakeLLMClient(FakeLLMClient):
    """Fake LLM client that can respond dynamically based on a factory function."""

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


class TestLibraryNormalizerIntegration:
    """Integration tests with real database."""

    async def test_merge_confirmed_writes_to_db(self, session_factory: SessionFactory) -> None:
        """LLM confirms merge -> DB updated: merged gets status='merged' + canonical_id,
        canonical stays active with canonical_id=NULL. Descriptions from merged widget
        that are NOT duplicates of canonical's descriptions are moved to canonical.
        """
        async with session_factory() as session, session.begin():
            # Create primitive for config widgets
            from src.app.repositories.primitive_repository import PrimitiveRepository

            await PrimitiveRepository(session).upsert(
                primitive_id="prim-1", version="1.0.0", description="Test", modes=["single"], params_schema={}
            )

            # Create two similar widgets
            w1 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [1, 2]}
            )
            w2 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [3, 4]}
            )

            # Main descriptions with embeddings - SAME text for both (tests deduplication)
            await _create_description(session, widget_id=w1.id, text="Array visualization", is_paraphrase=False)
            await _create_description(session, widget_id=w2.id, text="Array visualization", is_paraphrase=False)

            # w1 has higher usage_count
            from src.app.contracts.documents.statuses import SourceType
            from src.app.repositories.document_repository import DocumentRepository
            from src.app.repositories.user_repository import UserRepository

            user = await UserRepository(session).create(email="test@test.com", password_hash="h", monthly_limit=20)
            doc = await DocumentRepository(session).create(
                owner_id=user.id,
                title="Doc",
                source_type=SourceType.UPLOAD,
                object_key="k",
                mime_type="text/markdown",
                size_bytes=10,
                checksum="c" * 64,
            )
            part_id = await _create_part(session, doc.id)
            await _create_usage(session, part_id=part_id, widget_id=w1.id, directive_ref="d1")
            await _create_usage(session, part_id=part_id, widget_id=w1.id, directive_ref="d2")
            # w2 has 0 usages

        # Get candidate IDs to construct the decision
        async with session_factory() as session:
            repo = WidgetLibraryRepository(session)
            candidates = await repo.list_active_with_main_embedding()
            assert len(candidates) == 2
            c1, c2 = candidates[0], candidates[1]

        canonical = c1 if c1.usage_count >= c2.usage_count else c2
        other = c2 if canonical is c1 else c1

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(canonical.id), str(other.id)], reason="Same array viz")],
            rejected_ids=[],
        )

        dynamic_llm = DynamicFakeLLMClient()
        dynamic_llm.set_response_factory(lambda req: decision)

        metrics = RecordingMetricsCollector()
        decisions = DecisionLog(metrics=metrics)
        settings = NormalizerSettings(similarity=0.9, max_group_size=3000, dry_run=False)

        normalizer = LibraryNormalizer(
            session_factory=session_factory,
            repository_factory=WidgetLibraryRepository,
            llm=dynamic_llm,
            settings=settings,
            metrics=metrics,
            decisions=decisions,
        )

        report = await normalizer.run()

        assert report.merged == 1
        assert report.planned_merged == 1
        assert report.rejected == 0

        # Verify DB state
        async with session_factory() as session, session.begin():
            from sqlalchemy import select

            w1_check = (await session.scalars(select(Widget).where(Widget.id == w1.id))).one()
            w2_check = (await session.scalars(select(Widget).where(Widget.id == w2.id))).one()

            # Canonical should remain active, canonical_id=NULL
            assert w1_check.status == "active"
            assert w1_check.canonical_id is None

            # Other should be merged, canonical_id=w1.id
            assert w2_check.status == "merged"
            assert w2_check.canonical_id == w1.id

            # Descriptions: both had same text "Array visualization"
            # Deduplication keeps only one on canonical, other stays on merged widget
            from src.app.repositories.widget_description_repository import WidgetDescriptionRepository

            desc_repo = WidgetDescriptionRepository(session)
            w1_descs = await desc_repo.list_by_widget(w1.id)
            w2_descs = await desc_repo.list_by_widget(w2.id)

            assert len(w1_descs) == 1  # canonical keeps its description
            assert len(w2_descs) == 1  # duplicate stays on merged (deduplication skipped move)
            texts = {d.text for d in w1_descs}
            assert texts == {"Array visualization"}

    async def test_merge_moves_unique_descriptions_to_canonical(self, session_factory: SessionFactory) -> None:
        """When merged widget has unique descriptions (main + paraphrase) not present on canonical,
        they are moved to canonical. Duplicates (by normalized text) are skipped.
        """
        async with session_factory() as session, session.begin():
            from src.app.repositories.primitive_repository import PrimitiveRepository

            await PrimitiveRepository(session).upsert(
                primitive_id="prim-1", version="1.0.0", description="Test", modes=["single"], params_schema={}
            )

            # Canonical widget
            w1 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [1, 2]}
            )
            # Widget to be merged
            w2 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [3, 4]}
            )

            # Canonical has main description
            await _create_description(session, widget_id=w1.id, text="Array visualization", is_paraphrase=False)
            # Merged widget has: main (different), paraphrase (different),
            # and a duplicate of canonical's main
            await _create_description(session, widget_id=w2.id, text="Different array viz", is_paraphrase=False)
            await _create_description(session, widget_id=w2.id, text="Another paraphrase", is_paraphrase=True)
            await _create_description(
                session, widget_id=w2.id, text="Array visualization", is_paraphrase=False
            )  # duplicate of canonical's main

            # w1 has higher usage_count
            from src.app.contracts.documents.statuses import SourceType
            from src.app.repositories.document_repository import DocumentRepository
            from src.app.repositories.user_repository import UserRepository

            user = await UserRepository(session).create(email="test@test.com", password_hash="h", monthly_limit=20)
            doc = await DocumentRepository(session).create(
                owner_id=user.id,
                title="Doc",
                source_type=SourceType.UPLOAD,
                object_key="k",
                mime_type="text/markdown",
                size_bytes=10,
                checksum="c" * 64,
            )
            part_id = await _create_part(session, doc.id)
            await _create_usage(session, part_id=part_id, widget_id=w1.id, directive_ref="d1")
            # w2 has 0 usages

        # Get candidate IDs
        async with session_factory() as session:
            repo = WidgetLibraryRepository(session)
            candidates = await repo.list_active_with_main_embedding()
            assert len(candidates) == 2
            c1, c2 = candidates[0], candidates[1]

        canonical = c1 if c1.usage_count >= c2.usage_count else c2
        other = c2 if canonical is c1 else c1

        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(canonical.id), str(other.id)], reason="Same array viz")],
            rejected_ids=[],
        )

        dynamic_llm = DynamicFakeLLMClient()
        dynamic_llm.set_response_factory(lambda req: decision)

        metrics = RecordingMetricsCollector()
        decisions = DecisionLog(metrics=metrics)
        settings = NormalizerSettings(similarity=0.9, max_group_size=3000, dry_run=False)

        normalizer = LibraryNormalizer(
            session_factory=session_factory,
            repository_factory=WidgetLibraryRepository,
            llm=dynamic_llm,
            settings=settings,
            metrics=metrics,
            decisions=decisions,
        )

        report = await normalizer.run()

        assert report.merged == 1
        assert report.planned_merged == 1
        assert report.rejected == 0

        # Verify descriptions moved correctly
        async with session_factory() as session, session.begin():
            from src.app.repositories.widget_description_repository import WidgetDescriptionRepository

            desc_repo = WidgetDescriptionRepository(session)
            w1_descs = await desc_repo.list_by_widget(canonical.id)
            w2_descs = await desc_repo.list_by_widget(other.id)

            # Canonical should now have: its original main + merged's unique main + merged's paraphrase
            # = 3 total (deduplication skipped the duplicate "Array visualization")
            assert len(w1_descs) == 3
            # Merged widget keeps the duplicate description (deduplication skipped move)
            assert len(w2_descs) == 1

            texts = {d.text for d in w1_descs}
            assert texts == {"Array visualization", "Different array viz", "Another paraphrase"}

    async def test_excluded_widget_not_merged(self, session_factory: SessionFactory) -> None:
        """If a widget becomes excluded before merge, lock_active skips it."""
        async with session_factory() as session, session.begin():
            from src.app.repositories.primitive_repository import PrimitiveRepository

            await PrimitiveRepository(session).upsert(
                primitive_id="prim-1", version="1.0.0", description="Test", modes=["single"], params_schema={}
            )

            w1 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [1, 2]}
            )
            w2 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [3, 4]}
            )

            await _create_description(session, widget_id=w1.id, text="Viz", is_paraphrase=False)
            await _create_description(session, widget_id=w2.id, text="Viz", is_paraphrase=False)

        # Get candidate IDs
        async with session_factory() as session:
            repo = WidgetLibraryRepository(session)
            candidates = await repo.list_active_with_main_embedding()
            assert len(candidates) == 2
            c1, c2 = candidates[0], candidates[1]

        # Exclude c2 before merge
        async with session_factory() as session, session.begin():
            from sqlalchemy import select

            w = (await session.scalars(select(Widget).where(Widget.id == c2.id))).one()
            w.status = "excluded"

        canonical = c1  # c1 has same usage_count but earlier created_at (deterministic)
        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(canonical.id), str(c2.id)], reason="Same")],
            rejected_ids=[],
        )

        dynamic_llm = DynamicFakeLLMClient()
        dynamic_llm.set_response_factory(lambda req: decision)

        metrics = RecordingMetricsCollector()
        decisions = DecisionLog(metrics=metrics)
        settings = NormalizerSettings(similarity=0.9, max_group_size=3000, dry_run=False)

        normalizer = LibraryNormalizer(
            session_factory=session_factory,
            repository_factory=WidgetLibraryRepository,
            llm=dynamic_llm,
            settings=settings,
            metrics=metrics,
            decisions=decisions,
        )

        report = await normalizer.run()

        # c2 was excluded, so it's not in the candidate list from list_active_with_main_embedding
        # No merge is planned because only active widgets are considered
        assert report.merged == 0
        assert report.planned_merged == 0  # excluded widget not in candidates
        assert report.rejected == 0

        # Verify DB: both still active (c2 remains excluded, not merged)
        async with session_factory() as session, session.begin():
            from sqlalchemy import select

            w1_check = (await session.scalars(select(Widget).where(Widget.id == c1.id))).one()
            w2_check = (await session.scalars(select(Widget).where(Widget.id == c2.id))).one()
            assert w1_check.status == "active"
            assert w2_check.status == "excluded"  # Still excluded, not merged

    async def test_dry_run_no_db_changes(self, session_factory: SessionFactory) -> None:
        """dry_run=True -> no widget/description rows changed, merged=0, planned_merged=1."""
        async with session_factory() as session, session.begin():
            from src.app.repositories.primitive_repository import PrimitiveRepository

            await PrimitiveRepository(session).upsert(
                primitive_id="prim-1", version="1.0.0", description="Test", modes=["single"], params_schema={}
            )

            w1 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [1, 2]}
            )
            w2 = await _create_widget(
                session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"arr": [3, 4]}
            )

            await _create_description(session, widget_id=w1.id, text="Viz 1", is_paraphrase=False)
            await _create_description(session, widget_id=w2.id, text="Viz 2", is_paraphrase=False)

            # Snapshot before
            widgets_before = await _snapshot_widgets(session)
            descs_before = await _snapshot_descriptions(session)

        # Get candidate IDs
        async with session_factory() as session:
            repo = WidgetLibraryRepository(session)
            candidates = await repo.list_active_with_main_embedding()
            assert len(candidates) == 2
            c1, c2 = candidates[0], candidates[1]

        canonical = c1
        decision = MergeDecision(
            groups=[MergeGroup(widget_ids=[str(canonical.id), str(c2.id)], reason="Same")],
            rejected_ids=[],
        )

        dynamic_llm = DynamicFakeLLMClient()
        dynamic_llm.set_response_factory(lambda req: decision)

        metrics = RecordingMetricsCollector()
        decisions = DecisionLog(metrics=metrics)
        settings = NormalizerSettings(similarity=0.9, max_group_size=3000, dry_run=True)

        normalizer = LibraryNormalizer(
            session_factory=session_factory,
            repository_factory=WidgetLibraryRepository,
            llm=dynamic_llm,
            settings=settings,
            metrics=metrics,
            decisions=decisions,
        )

        report = await normalizer.run()

        # In dry-run: merged=0, planned_merged=1
        assert report.merged == 0
        assert report.planned_merged == 1
        assert report.rejected == 0

        # Snapshot after
        async with session_factory() as session, session.begin():
            widgets_after = await _snapshot_widgets(session)
            descs_after = await _snapshot_descriptions(session)

        # Compare snapshots - should be identical
        assert widgets_after == widgets_before
        assert descs_after == descs_before

        # But decision should be logged (check via metrics)
        merge_counters = metrics.counters_named("library.merges")
        assert len(merge_counters) == 1
        assert merge_counters[0].labels.get("outcome") == "merged"
