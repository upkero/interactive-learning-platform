"""Repository for library-level widget operations (merge, search, canonicalization)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.solver.merge_candidate import MergeCandidate
from src.app.contracts.widgets import WidgetKind, WidgetStatus
from src.app.models.widget import Widget
from src.app.models.widget_description import WidgetDescription
from src.app.models.widget_usage import WidgetUsage


class WidgetLibraryRepository:
    """Read candidates and persist library merges."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active_with_main_embedding(self) -> list[MergeCandidate]:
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
            .where(Widget.status == WidgetStatus.ACTIVE.value)
            .order_by(Widget.created_at, Widget.id)
        )

        rows = (await self._session.execute(stmt)).all()

        result: list[MergeCandidate] = []
        for row in rows:
            params_json = None
            if row.params is not None:
                params_json = json.dumps(row.params, sort_keys=True, ensure_ascii=False)
            result.append(
                MergeCandidate(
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

        stmt = (
            select(Widget.id)
            .where(Widget.id.in_(widget_ids), Widget.status == WidgetStatus.ACTIVE.value)
            .order_by(Widget.id)
            .with_for_update()
        )
        rows = (await self._session.scalars(stmt)).all()
        return set(rows)

    async def mark_merged(self, widget_ids: Sequence[UUID], *, canonical_id: UUID) -> None:
        """Mark the given widgets as merged, setting their canonical_id.

        Callers hold locks on the active source and target widgets. Existing
        merged widgets that point to a source are redirected to the new target
        in the same transaction, so each reference stays one hop.
        """
        if not widget_ids:
            return

        active_sources = Widget.id.in_(widget_ids) & (Widget.status == WidgetStatus.ACTIVE.value)
        merged_dependents = Widget.canonical_id.in_(widget_ids) & (Widget.status == WidgetStatus.MERGED.value)
        stmt = (
            update(Widget)
            .where(active_sources | merged_dependents)
            .values(status=WidgetStatus.MERGED.value, canonical_id=canonical_id)
        )
        await self._session.execute(stmt)
        await self._session.flush()

    async def copy_search_descriptions(self, *, from_ids: Sequence[UUID], to_id: UUID) -> int:
        """Copy distinct source descriptions as alternative search texts on the target.

        Keeping the originals makes reactivation possible with only a status
        change. The copies are paraphrases so they cannot displace the target's
        own main description in later normalization or resolution.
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
        src_stmt = (
            select(WidgetDescription)
            .where(WidgetDescription.widget_id.in_(from_ids))
            .order_by(WidgetDescription.is_paraphrase, WidgetDescription.created_at, WidgetDescription.id)
        )
        src_descriptions = (await self._session.scalars(src_stmt)).all()

        copied = 0
        for desc in src_descriptions:
            normalized = _normalize(desc.text)
            if normalized in existing_normalized:
                continue
            self._session.add(
                WidgetDescription(widget_id=to_id, text=desc.text, is_paraphrase=True, embedding=desc.embedding)
            )
            existing_normalized.add(normalized)
            copied += 1

        if copied:
            await self._session.flush()

        return copied
