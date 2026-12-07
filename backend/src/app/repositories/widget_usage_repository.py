"""Repository of widget usages."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.widgets import UsageStatus, WidgetUsageDraft, WidgetUsageRecord
from src.app.exceptions.widgets import WidgetsIntegrityError, WidgetUsageDuplicateError
from src.app.interfaces.repositories.widgets import WidgetUsageRepositoryProtocol
from src.app.models.document_part import DocumentPart
from src.app.models.user_material import UserMaterial
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories._errors import constraint_name

WIDGET_USAGE_UNIQUE: str = "uq_widget_usages_part_id_directive_ref"


class WidgetUsageRepository(WidgetUsageRepositoryProtocol):
    """Access to the widget_usages table."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _to_record(row: WidgetUsage) -> WidgetUsageRecord:
        return WidgetUsageRecord(
            id=row.id,
            part_id=row.part_id,
            widget_id=row.widget_id,
            directive_ref=row.directive_ref,
            params=dict(row.params) if row.params is not None else None,
            position=row.position,
            status=UsageStatus(row.status),
            created_at=row.created_at,
        )

    async def get(self, usage_id: UUID) -> WidgetUsageRecord | None:
        row = await self._session.get(WidgetUsage, usage_id)
        return self._to_record(row) if row is not None else None

    async def list_ready_for_part(self, part_id: UUID) -> list[WidgetUsageRecord]:
        stmt = select(WidgetUsage).where(WidgetUsage.part_id == part_id, WidgetUsage.status == UsageStatus.READY.value)
        return [self._to_record(row) for row in await self._session.scalars(stmt)]

    async def find_accessible_part(self, widget_id: UUID, user_id: UUID, part_id: UUID | None) -> UUID | None:
        stmt = (
            select(WidgetUsage.part_id)
            .join(DocumentPart, DocumentPart.id == WidgetUsage.part_id)
            .join(UserMaterial, UserMaterial.document_id == DocumentPart.document_id)
            .where(WidgetUsage.widget_id == widget_id, UserMaterial.user_id == user_id)
        )
        if part_id is not None:
            stmt = stmt.where(WidgetUsage.part_id == part_id)
        return (await self._session.scalars(stmt.limit(1))).first()

    async def add_many(self, part_id: UUID, usages: Sequence[WidgetUsageDraft]) -> list[WidgetUsageRecord]:
        """Insert new usages; only flush, never commit."""
        created = [
            WidgetUsage(
                part_id=part_id,
                widget_id=draft.widget_id,
                directive_ref=draft.directive_ref,
                params=draft.params,
                position=draft.position,
                status=draft.status.value,
            )
            for draft in usages
        ]
        self._session.add_all(created)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            if constraint_name(exc) == WIDGET_USAGE_UNIQUE:
                raise WidgetUsageDuplicateError from exc
            raise WidgetsIntegrityError from exc
        return [self._to_record(row) for row in created]

    async def upsert_many(self, part_id: UUID, usages: Sequence[WidgetUsageDraft]) -> list[WidgetUsageRecord]:
        """Upsert widget_usages by (part_id, directive_ref).

        Updates the existing row and preserves its id and created_at.
        """
        records: list[WidgetUsageRecord] = []
        for draft in usages:
            stmt = (
                insert(WidgetUsage)
                .values(
                    part_id=part_id,
                    widget_id=draft.widget_id,
                    directive_ref=draft.directive_ref,
                    params=draft.params,
                    position=draft.position,
                    status=draft.status.value,
                )
                .on_conflict_do_update(
                    index_elements=["part_id", "directive_ref"],
                    set_={
                        "widget_id": draft.widget_id,
                        "params": draft.params,
                        "position": draft.position,
                        "status": draft.status.value,
                    },
                )
                .returning(WidgetUsage)
            )
            result = await self._session.execute(stmt)
            records.extend(self._to_record(row) for row in result.scalars().all())
        return records

    async def set_status(self, usage_id: UUID, status: UsageStatus) -> None:
        row = await self._session.get(WidgetUsage, usage_id)
        if row is not None:
            row.status = status.value
            await self._session.flush()

    async def list_pending(self, part_id: UUID) -> list[WidgetUsageRecord]:
        """Pending usages of one part, ordered by their position in the page."""
        rows = await self._session.scalars(
            select(WidgetUsage)
            .where(
                WidgetUsage.part_id == part_id,
                WidgetUsage.status == UsageStatus.PENDING.value,
            )
            .order_by(WidgetUsage.position, WidgetUsage.directive_ref)
        )
        return [self._to_record(row) for row in rows.all()]

    async def upsert(
        self,
        part_id: UUID,
        directive_ref: str,
        *,
        widget_id: UUID | None,
        params: dict[str, Any] | None,
        position: int,
        status: UsageStatus,
    ) -> WidgetUsageRecord:
        """Atomic upsert by (part_id, directive_ref) using PostgreSQL ON CONFLICT."""
        stmt = (
            insert(WidgetUsage)
            .values(
                # The ORM default of ``id`` does not apply to a Core insert.
                id=uuid4(),
                part_id=part_id,
                directive_ref=directive_ref,
                widget_id=widget_id,
                params=params,
                position=position,
                status=status.value,
            )
            .on_conflict_do_update(
                index_elements=["part_id", "directive_ref"],
                set_={
                    "widget_id": widget_id,
                    "params": params,
                    "position": position,
                    "status": status.value,
                },
            )
            .returning(WidgetUsage)
        )
        result = await self._session.execute(stmt)
        row = result.scalars().one()
        return self._to_record(row)
