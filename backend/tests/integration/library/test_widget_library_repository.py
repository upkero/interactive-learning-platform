"""Integration tests for WidgetLibraryRepository against real Postgres."""

import json
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.widgets import WidgetKind
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories.widget_library_repository import WidgetLibraryRepository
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


async def test_list_active_with_main_embedding_returns_only_active_with_embedding(
    session_factory: SessionFactory,
) -> None:
    """Only active widgets with a main (non-paraphrase) description with embedding are returned."""
    async with session_factory() as session, session.begin():
        # Create a primitive for config widget
        from src.app.repositories.primitive_repository import PrimitiveRepository

        await PrimitiveRepository(session).upsert(
            primitive_id="prim-1", version="1.0.0", description="Test primitive", modes=["single"], params_schema={}
        )

        # Active widget with main description + embedding
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tsx1", compiled_js="js1")
        await _create_description(session, widget_id=w1.id, text="Main description for w1", is_paraphrase=False)

        # Active widget WITHOUT main description (only paraphrase)
        w2 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tsx2", compiled_js="js2")
        await _create_description(session, widget_id=w2.id, text="Paraphrase only", is_paraphrase=True)

        # Excluded widget with main description + embedding
        w4 = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="tsx4", compiled_js="js4", status="excluded"
        )
        await _create_description(session, widget_id=w4.id, text="Excluded widget", is_paraphrase=False)

        # Merged widget with main description + embedding
        w5 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tsx5", compiled_js="js5", status="merged")
        await _create_description(session, widget_id=w5.id, text="Merged widget", is_paraphrase=False)

        # Config widget with main description + embedding
        w6 = await _create_widget(
            session, kind=WidgetKind.CONFIG, primitive_id="prim-1", mode="single", params={"k": "v"}
        )
        await _create_description(session, widget_id=w6.id, text="Config widget", is_paraphrase=False)

        repo = WidgetLibraryRepository(session)
        results = await repo.list_active_with_main_embedding()

    # Only w1 and w6 should be returned (w2 has only paraphrase, w4 excluded, w5 merged)
    assert len(results) == 2
    returned_ids = {r.id for r in results}
    assert returned_ids == {w1.id, w6.id}

    # Check w1 details
    r1 = next(r for r in results if r.id == w1.id)
    assert r1.kind == WidgetKind.CODE
    assert r1.primitive_id is None
    assert r1.mode is None
    assert r1.description == "Main description for w1"
    assert len(r1.embedding) == 1024
    assert r1.usage_count == 0
    assert r1.params_json is None
    assert r1.source_tsx == "tsx1"

    # Check w6 details
    r6 = next(r for r in results if r.id == w6.id)
    assert r6.kind == WidgetKind.CONFIG
    assert r6.primitive_id == "prim-1"
    assert r6.mode == "single"
    assert r6.description == "Config widget"
    assert r6.params_json == json.dumps({"k": "v"}, sort_keys=True, ensure_ascii=False)
    assert r6.source_tsx is None


async def test_list_active_usage_count_counts_all_usages(session_factory: SessionFactory) -> None:
    """usage_count counts ALL widget_usages rows for the widget (LEFT JOIN, coalesce 0)."""
    async with session_factory() as session, session.begin():
        # Create a document and part for usages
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

        # Widget with 3 usages
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1")
        await _create_description(session, widget_id=w1.id, text="Widget 1", is_paraphrase=False)
        await _create_usage(session, part_id=part_id, widget_id=w1.id, directive_ref="d1", position=0)
        await _create_usage(session, part_id=part_id, widget_id=w1.id, directive_ref="d2", position=1)
        await _create_usage(session, part_id=part_id, widget_id=w1.id, directive_ref="d3", position=2)

        # Widget with 0 usages
        w2 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t2", compiled_js="j2")
        await _create_description(session, widget_id=w2.id, text="Widget 2", is_paraphrase=False)

        repo = WidgetLibraryRepository(session)
        results = await repo.list_active_with_main_embedding()

    assert len(results) == 2
    r1 = next(r for r in results if r.id == w1.id)
    r2 = next(r for r in results if r.id == w2.id)
    assert r1.usage_count == 3
    assert r2.usage_count == 0


async def test_list_active_deterministic_main_description_pick(session_factory: SessionFactory) -> None:
    """When multiple main descriptions exist, pick deterministically by created_at then id."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1")
        # Create two main descriptions
        await _create_description(session, widget_id=w1.id, text="First main", is_paraphrase=False)
        await _create_description(session, widget_id=w1.id, text="Second main", is_paraphrase=False)

        repo = WidgetLibraryRepository(session)
        results1 = await repo.list_active_with_main_embedding()
        results2 = await repo.list_active_with_main_embedding()

    assert len(results1) == 1
    assert len(results2) == 1
    # Same description should be picked both times (deterministic)
    assert results1[0].description == results2[0].description
    assert results1[0].description in ("First main", "Second main")


async def test_list_active_sorts_deterministically(session_factory: SessionFactory) -> None:
    """Results are sorted deterministically by created_at, then id."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1")
        await _create_description(session, widget_id=w1.id, text="Widget 1", is_paraphrase=False)

        w2 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t2", compiled_js="j2")
        await _create_description(session, widget_id=w2.id, text="Widget 2", is_paraphrase=False)

        repo = WidgetLibraryRepository(session)
        results1 = await repo.list_active_with_main_embedding()
        results2 = await repo.list_active_with_main_embedding()

    assert len(results1) == 2
    assert len(results2) == 2
    # Order should be consistent between calls (deterministic)
    assert [r.id for r in results1] == [r.id for r in results2]
    assert {r.id for r in results1} == {w1.id, w2.id}


async def test_lock_active_returns_only_active_widgets(session_factory: SessionFactory) -> None:
    """lock_active returns only widgets with status='active'."""
    async with session_factory() as session, session.begin():
        w_active = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1", status="active"
        )
        w_excluded = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="t2", compiled_js="j2", status="excluded"
        )
        w_merged = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="t3", compiled_js="j3", status="merged"
        )

        repo = WidgetLibraryRepository(session)
        locked = await repo.lock_active([w_active.id, w_excluded.id, w_merged.id, uuid4()])

    assert locked == {w_active.id}


async def test_lock_active_empty_input_returns_empty_set(session_factory: SessionFactory) -> None:
    """lock_active with empty input returns empty set."""
    async with session_factory() as session, session.begin():
        repo = WidgetLibraryRepository(session)
        locked = await repo.lock_active([])

    assert locked == set()


async def test_mark_merged_sets_status_and_canonical_id(session_factory: SessionFactory) -> None:
    """mark_merged sets status='merged' and canonical_id on active widgets."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1", status="active")
        w2 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t2", compiled_js="j2", status="active")
        canonical = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="tc", compiled_js="jc", status="active"
        )

        repo = WidgetLibraryRepository(session)
        await repo.mark_merged([w1.id, w2.id], canonical_id=canonical.id)

        # Verify via fresh query (raw SQL update doesn't update identity map)
        from sqlalchemy import select

        w1_check = (await session.scalars(select(Widget).where(Widget.id == w1.id))).one()
        w2_check = (await session.scalars(select(Widget).where(Widget.id == w2.id))).one()
        canonical_check = (await session.scalars(select(Widget).where(Widget.id == canonical.id))).one()

    assert w1_check.status == "merged"
    assert w1_check.canonical_id == canonical.id
    assert w2_check.status == "merged"
    assert w2_check.canonical_id == canonical.id
    # Canonical widget should remain active with no canonical_id
    assert canonical_check.status == "active"
    assert canonical_check.canonical_id is None


async def test_mark_merged_idempotent_already_merged_not_updated(session_factory: SessionFactory) -> None:
    """mark_merged is idempotent: already merged widgets are not updated again."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1", status="active")
        canonical = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="tc", compiled_js="jc", status="active"
        )

        repo = WidgetLibraryRepository(session)
        await repo.mark_merged([w1.id], canonical_id=canonical.id)
        await repo.mark_merged([w1.id], canonical_id=canonical.id)  # Second call

        # Verify via fresh query (raw SQL update doesn't update identity map)
        from sqlalchemy import select

        w1_check = (await session.scalars(select(Widget).where(Widget.id == w1.id))).one()

    assert w1_check.status == "merged"
    assert w1_check.canonical_id == canonical.id


async def test_mark_merged_only_affects_active_widgets(session_factory: SessionFactory) -> None:
    """mark_merged only affects widgets with status='active'."""
    async with session_factory() as session, session.begin():
        w_excluded = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1", status="excluded"
        )
        w_merged = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="t2", compiled_js="j2", status="merged"
        )
        canonical = await _create_widget(
            session, kind=WidgetKind.CODE, source_tsx="tc", compiled_js="jc", status="active"
        )

        repo = WidgetLibraryRepository(session)
        await repo.mark_merged([w_excluded.id, w_merged.id], canonical_id=canonical.id)

        from sqlalchemy import select

        w_excluded_check = (await session.scalars(select(Widget).where(Widget.id == w_excluded.id))).one()
        w_merged_check = (await session.scalars(select(Widget).where(Widget.id == w_merged.id))).one()

    # Excluded and merged widgets should not be changed
    assert w_excluded_check.status == "excluded"
    assert w_excluded_check.canonical_id is None
    assert w_merged_check.status == "merged"
    assert w_merged_check.canonical_id is None


async def test_copy_search_descriptions_keeps_originals_and_adds_paraphrases(session_factory: SessionFactory) -> None:
    """The target is searchable by every source description without losing the originals."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1")
        w2 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t2", compiled_js="j2")
        target = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tt", compiled_js="jt")

        await _create_description(session, widget_id=w1.id, text="Main from w1", is_paraphrase=False)
        await _create_description(session, widget_id=w1.id, text="Paraphrase from w1", is_paraphrase=True)
        await _create_description(session, widget_id=w2.id, text="Main from w2", is_paraphrase=False)

        repo = WidgetLibraryRepository(session)
        moved = await repo.copy_search_descriptions(from_ids=[w1.id, w2.id], to_id=target.id)

        # Verify by querying descriptions
        from src.app.repositories.widget_description_repository import WidgetDescriptionRepository

        desc_repo = WidgetDescriptionRepository(session)
        target_descs = await desc_repo.list_by_widget(target.id)
        w1_descs = await desc_repo.list_by_widget(w1.id)
        w2_descs = await desc_repo.list_by_widget(w2.id)

    assert moved == 3
    assert len(target_descs) == 3
    assert len(w1_descs) == 2
    assert len(w2_descs) == 1
    assert all(d.is_paraphrase for d in target_descs)
    texts = {d.text for d in target_descs}
    assert texts == {"Main from w1", "Paraphrase from w1", "Main from w2"}


async def test_copy_search_descriptions_skips_duplicate_normalized_text(session_factory: SessionFactory) -> None:
    """copy_search_descriptions skips descriptions whose normalized text already exists on target."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1")
        target = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tt", compiled_js="jt")

        # Target already has "Hello World"
        await _create_description(session, widget_id=target.id, text="Hello World", is_paraphrase=False)
        # Source has "hello  world" (different case, extra spaces) - should be skipped
        await _create_description(session, widget_id=w1.id, text="hello  world", is_paraphrase=False)
        # Source has "Different text" - should be moved
        await _create_description(session, widget_id=w1.id, text="Different text", is_paraphrase=True)

        repo = WidgetLibraryRepository(session)
        moved = await repo.copy_search_descriptions(from_ids=[w1.id], to_id=target.id)

        from src.app.repositories.widget_description_repository import WidgetDescriptionRepository

        desc_repo = WidgetDescriptionRepository(session)
        target_descs = await desc_repo.list_by_widget(target.id)
        w1_descs = await desc_repo.list_by_widget(w1.id)

    assert moved == 1
    assert len(target_descs) == 2
    assert len(w1_descs) == 2
    target_texts = {d.text for d in target_descs}
    assert target_texts == {"Hello World", "Different text"}
    assert {d.text for d in w1_descs} == {"hello  world", "Different text"}


async def test_copy_search_descriptions_preserves_text_and_embedding(session_factory: SessionFactory) -> None:
    """Copied paraphrases preserve their original search text and embedding."""
    async with session_factory() as session, session.begin():
        w1 = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="t1", compiled_js="j1")
        target = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tt", compiled_js="jt")

        embedding = [0.5] * 1024
        await _create_description(
            session, widget_id=w1.id, text="Test description", is_paraphrase=True, embedding=embedding
        )

        repo = WidgetLibraryRepository(session)
        await repo.copy_search_descriptions(from_ids=[w1.id], to_id=target.id)

        from src.app.repositories.widget_description_repository import WidgetDescriptionRepository

        desc_repo = WidgetDescriptionRepository(session)
        target_descs = await desc_repo.list_by_widget(target.id)

    assert len(target_descs) == 1
    moved = target_descs[0]
    assert moved.text == "Test description"
    assert moved.is_paraphrase is True
    assert moved.embedding == embedding


async def test_copy_search_descriptions_empty_from_ids_returns_zero(session_factory: SessionFactory) -> None:
    """copy_search_descriptions with empty from_ids returns 0."""
    async with session_factory() as session, session.begin():
        target = await _create_widget(session, kind=WidgetKind.CODE, source_tsx="tt", compiled_js="jt")
        repo = WidgetLibraryRepository(session)
        moved = await repo.copy_search_descriptions(from_ids=[], to_id=target.id)
    assert moved == 0
