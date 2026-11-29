"""Repository for library-level widget operations (merge, search, canonicalization)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.widgets import WidgetKind
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription
from src.app.models.widget_usage import WidgetUsage


@dataclass(frozen=True, slots=True)
class LibraryWidget:
    """A widget with its main description and usage count for library operations."""

    id: UUID
    kind: WidgetKind
    primitive_id: str | None
    mode: str | None
    description: str
    embedding: list[float]
    usage_count: int
    created_at: datetime
    params_json: str | None
    source_tsx: str | None


class WidgetLibraryRepository:
    """Library-level operations on widgets: listing active with embeddings, locking, merging, moving descriptions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active_with_main_embedding(self) -> list[LibraryWidget]:
        """Return all active widgets with their main (non-paraphrase) description that has an embedding.

        Only widgets with status='active' are returned. For each widget, exactly one main description
        (is_paraphrase=false, embedding NOT NULL) is selected deterministically (earliest created_at, then id).
        usage_count counts ALL widget_usages rows for that widget (LEFT JOIN, coalesce 0).
        """
        # Subquery: main descriptions (non-paraphrase, with embedding) per widget, deterministic pick
        main_desc_subq = (
            select(
                WidgetDescription.widget_id,
                WidgetDescription.text.label("description"),
                WidgetDescription.embedding,
                func.row_number()
                .over(
                    partition_by=WidgetDescription.widget_id,
                    order_by=(WidgetDescription.created_at, WidgetDescription.id),
                )
                .label("rn"),
            )
            .where(
                WidgetDescription.is_paraphrase.is_(False),
                WidgetDescription.embedding.is_not(None),
            )
            .subquery()
        )

        main_desc = (
            select(
                main_desc_subq.c.widget_id,
                main_desc_subq.c.description,
                main_desc_subq.c.embedding,
            )
            .where(main_desc_subq.c.rn == 1)
            .subquery()
        )

        # Subquery: usage count per widget (all usages, no status filter)
        usage_count_subq = (
            select(
                WidgetUsage.widget_id,
                func.count(WidgetUsage.id).label("usage_count"),
            )
            .group_by(WidgetUsage.widget_id)
            .subquery()
        )

        # Main query: active widgets joined with main description and usage count
        stmt = (
            select(
                Widget.id,
                Widget.kind,
                Widget.primitive_id,
                Widget.mode,
                Widget.params,
                Widget.source_tsx,
                Widget.created_at,
                main_desc.c.description,
                main_desc.c.embedding,
                func.coalesce(usage_count_subq.c.usage_count, 0).label("usage_count"),
            )
            .join(main_desc, main_desc.c.widget_id == Widget.id)
            .outerjoin(usage_count_subq, usage_count_subq.c.widget_id == Widget.id)
            .where(Widget.status == "active")
            .order_by(Widget.created_at, Widget.id)
        )

        rows = (await self._session.execute(stmt)).all()

        result: list[LibraryWidget] = []
        for row in rows:
            params_json = None
            if row.params is not None:
                params_json = json.dumps(row.params, sort_keys=True, ensure_ascii=False)
            result.append(
                LibraryWidget(
                    id=row.id,
                    kind=WidgetKind(row.kind),
                    primitive_id=row.primitive_id,
                    mode=row.mode,
                    description=row.description,
                    embedding=list(row.embedding),
                    usage_count=row.usage_count,
                    created_at=row.created_at,
                    params_json=params_json,
                    source_tsx=row.source_tsx,
                )
            )
        return result

    async def lock_active(self, widget_ids: Sequence[UUID]) -> set[UUID]:
        """Lock the given widget ids FOR UPDATE, returning only those that are currently active.

        Widgets with status 'excluded' or 'merged' are not returned (not locked, not in result).
        """
        if not widget_ids:
            return set()

        stmt = select(Widget.id).where(Widget.id.in_(widget_ids), Widget.status == "active").with_for_update()
        rows = (await self._session.scalars(stmt)).all()
        return set(rows)

    async def mark_merged(self, widget_ids: Sequence[UUID], *, canonical_id: UUID) -> None:
        """Mark the given widgets as merged, setting their canonical_id.

        Idempotent: widgets already 'merged' are not updated again.
        Only widgets currently 'active' are affected.
        """
        if not widget_ids:
            return

        stmt = (
            update(Widget)
            .where(
                Widget.id.in_(widget_ids),
                Widget.status == "active",
            )
            .values(status="merged", canonical_id=canonical_id)
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def move_descriptions(self, *, from_ids: Sequence[UUID], to_id: UUID) -> int:
        """Move ALL descriptions (main and paraphrases) from source widgets to the target widget.

        Descriptions whose normalized text (casefold + collapsed whitespace) already exists
        on the target widget are skipped (not duplicated). Text, embedding, is_paraphrase
        are preserved. Returns the number of rows moved.
        """
        if not from_ids:
            return 0

        # Get normalized texts already present on the target widget
        existing_stmt = select(WidgetDescription.text).where(WidgetDescription.widget_id == to_id)
        existing_rows = (await self._session.scalars(existing_stmt)).all()

        def _normalize(text: str) -> str:
            return " ".join(text.casefold().split())

        existing_normalized = {_normalize(t) for t in existing_rows}

        # Fetch all descriptions from source widgets
        src_stmt = select(WidgetDescription).where(WidgetDescription.widget_id.in_(from_ids))
        src_descriptions = (await self._session.scalars(src_stmt)).all()

        moved = 0
        for desc in src_descriptions:
            normalized = _normalize(desc.text)
            if normalized in existing_normalized:
                continue
            desc.widget_id = to_id
            existing_normalized.add(normalized)
            moved += 1

        if moved:
            await self._session.flush()

        return moved
