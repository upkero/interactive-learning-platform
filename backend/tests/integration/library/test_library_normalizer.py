"""Integration tests for LibraryNormalizer against real Postgres (story 2.8)."""

import asyncio
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.widgets import WidgetKind, WidgetStatus
from src.app.core.settings.normalizer import NormalizerSettings
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription
from src.app.models.widget_usage import WidgetUsage
from src.app.observability.decision_log import DecisionLog
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.services.solver.library.library_normalizer import LibraryNormalizer, NormalizationReport
from src.app.services.solver.library.prompts import MergeDecision, MergeGroup
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.library.normalization_helpers import (
    DynamicFakeLLMClient,
    _snapshot_descriptions,
    _snapshot_widgets,
)
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration
_BACKEND = Path(__file__).resolve().parents[3]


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


class TestLibraryNormalizerIntegration:
    """Integration tests with real database."""

    async def test_merge_confirmed_writes_to_db(self, session_factory: SessionFactory) -> None:
        """LLM confirms merge -> DB updated: merged gets status='merged' + canonical_id,
        canonical stays active with canonical_id=NULL and its search descriptions stay unique.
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
            assert len(w2_descs) == 1  # duplicate stays on merged (deduplication skipped the copy)
            texts = {d.text for d in w1_descs}
            assert texts == {"Array visualization"}

    async def test_merge_preserves_canonical_main_and_copies_distinct_descriptions(
        self, session_factory: SessionFactory
    ) -> None:
        """Source descriptions remain available and only distinct texts are copied as paraphrases."""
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

            # The source description is older, but must never replace the canonical main.
            source_main = await _create_description(
                session, widget_id=w2.id, text="Different array viz", is_paraphrase=False
            )
            canonical_main = await _create_description(
                session, widget_id=w1.id, text="Array visualization", is_paraphrase=False
            )
            source_main.created_at = canonical_main.created_at - timedelta(days=1)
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

        # Verify both widgets retain their main description, and only the canonical remains a candidate.
        async with session_factory() as session, session.begin():
            from src.app.repositories.widget_description_repository import WidgetDescriptionRepository

            desc_repo = WidgetDescriptionRepository(session)
            w1_descs = await desc_repo.list_by_widget(canonical.id)
            w2_descs = await desc_repo.list_by_widget(other.id)

            # Canonical should now have: its original main + merged's unique main + merged's paraphrase
            # = 3 total (deduplication skipped the duplicate "Array visualization")
            assert len(w1_descs) == 3
            assert len(w2_descs) == 3
            assert {d.text for d in w1_descs if d.is_paraphrase} == {"Different array viz", "Another paraphrase"}

            candidates = await WidgetLibraryRepository(session).list_active_with_main_embedding()
            assert [(candidate.id, candidate.description) for candidate in candidates] == [
                (canonical.id, "Array visualization")
            ]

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


async def _merge_code_pair(
    session_factory: SessionFactory,
    *widget_ids: UUID,
    repository_factory: type[WidgetLibraryRepository] = WidgetLibraryRepository,
    metrics: RecordingMetricsCollector | None = None,
) -> NormalizationReport:
    llm = DynamicFakeLLMClient()
    decision = MergeDecision(
        groups=[MergeGroup(widget_ids=[str(widget_id) for widget_id in widget_ids], reason="Same interaction")],
        rejected_ids=[],
    )
    llm.set_response_factory(lambda _: decision)
    metrics = metrics if metrics is not None else RecordingMetricsCollector()
    return await LibraryNormalizer(
        session_factory=session_factory,
        repository_factory=repository_factory,
        llm=llm,
        settings=NormalizerSettings(dry_run=False),
        metrics=metrics,
        decisions=DecisionLog(metrics=metrics),
    ).run()


class _FailingDescriptionCopy(WidgetLibraryRepository):
    async def copy_search_descriptions(self, *, from_ids: Sequence[UUID], to_id: UUID) -> int:
        await super().copy_search_descriptions(from_ids=from_ids, to_id=to_id)
        raise RuntimeError("failure after writes")


async def test_merge_rolls_back_status_and_descriptions_after_failed_write(session_factory: SessionFactory) -> None:
    async with session_factory() as session, session.begin():
        first = await _create_widget(session, mode="steps", source_tsx="source", compiled_js="code-a")
        second = await _create_widget(session, mode="steps", source_tsx="source", compiled_js="code-b")
        await _create_description(session, widget_id=first.id, text="A")
        await _create_description(session, widget_id=second.id, text="B")
        widgets_before = await _snapshot_widgets(session)
        descriptions_before = await _snapshot_descriptions(session)

    metrics = RecordingMetricsCollector()
    with pytest.raises(RuntimeError, match="failure after writes"):
        await _merge_code_pair(
            session_factory, first.id, second.id, repository_factory=_FailingDescriptionCopy, metrics=metrics
        )

    assert not metrics.counters_named("library.merges")
    async with session_factory() as session:
        assert await _snapshot_widgets(session) == widgets_before
        assert await _snapshot_descriptions(session) == descriptions_before


async def test_second_merge_flattens_canonical_links_and_downgrade_restores_searchable_rows(
    session_factory: SessionFactory,
) -> None:
    async with session_factory() as session, session.begin():
        first = await _create_widget(session, mode="steps", source_tsx="source", compiled_js="code-a")
        second = await _create_widget(session, mode="steps", source_tsx="source", compiled_js="code-b")
        second.created_at = first.created_at - timedelta(days=1)
        await _create_description(session, widget_id=first.id, text="A")
        await _create_description(session, widget_id=second.id, text="B")

    assert (await _merge_code_pair(session_factory, first.id, second.id)).merged == 1

    async with session_factory() as session, session.begin():
        first_after_merge = await WidgetRepository(session).get(first.id)
        assert first_after_merge is not None and first_after_merge.canonical_id == second.id
        third = await _create_widget(session, mode="steps", source_tsx="source", compiled_js="code-c")
        third.created_at = second.created_at - timedelta(days=1)
        await _create_description(session, widget_id=third.id, text="C")

    assert (await _merge_code_pair(session_factory, second.id, third.id)).merged == 1

    async with session_factory() as session:
        widgets = {
            widget.id: widget for widget in await WidgetRepository(session).get_many([first.id, second.id, third.id])
        }
        assert widgets[first.id].status is widgets[second.id].status is WidgetStatus.MERGED
        assert widgets[first.id].canonical_id == widgets[second.id].canonical_id == third.id
        assert widgets[third.id].status is WidgetStatus.ACTIVE and widgets[third.id].canonical_id is None
        descriptions = await _snapshot_descriptions(session)
        assert {description["text"] for description in descriptions[third.id]} == {"A", "B", "C"}

    config = Config(str(_BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND / "migrations"))
    try:
        await asyncio.to_thread(command.downgrade, config, "0006_widget_labels")
        async with session_factory() as session:
            # Query only columns in the historical schema at this revision.
            widgets_after = (
                await session.execute(
                    select(Widget.status, Widget.canonical_id).where(Widget.id.in_([first.id, second.id, third.id]))
                )
            ).all()
            assert len(widgets_after) == 3
            assert all(widget.status == WidgetStatus.ACTIVE and widget.canonical_id is None for widget in widgets_after)
            candidate_descriptions = {
                candidate.id: candidate.description
                for candidate in await WidgetLibraryRepository(session).list_active_with_main_embedding()
            }
            assert candidate_descriptions == {first.id: "A", second.id: "B", third.id: "C"}
    finally:
        await asyncio.to_thread(command.upgrade, config, "head")
