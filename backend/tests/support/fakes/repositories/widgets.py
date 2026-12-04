"""In-memory fakes of the widget repositories."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

from src.app.contracts.solver.widget_candidate import WidgetWithDescription
from src.app.contracts.widgets import (
    PrimitiveRecord,
    ReportReason,
    ReportRecord,
    UsageStatus,
    WidgetDescriptionRecord,
    WidgetFormat,
    WidgetKind,
    WidgetRecord,
    WidgetStatus,
    WidgetUsageDraft,
    WidgetUsageRecord,
)
from src.app.interfaces.repositories.widgets import (
    PrimitiveRepositoryProtocol,
    ReportRepositoryProtocol,
    WidgetDescriptionRepositoryProtocol,
    WidgetRepositoryProtocol,
    WidgetUsageRepositoryProtocol,
)
from tests.support.time import now


class FakePrimitiveRepository(PrimitiveRepositoryProtocol):
    """Dict-backed stub mirroring PrimitiveRepository API."""

    def __init__(self) -> None:
        self._primitives: dict[str, PrimitiveRecord] = {}

    async def get(self, primitive_id: str) -> PrimitiveRecord | None:
        return self._primitives.get(primitive_id)

    async def list_all(self) -> list[PrimitiveRecord]:
        return sorted(self._primitives.values(), key=lambda p: p.id)

    async def upsert(
        self,
        *,
        primitive_id: str,
        version: str,
        description: str,
        modes: list[str],
        params_schema: dict[str, Any],
    ) -> PrimitiveRecord:
        created = PrimitiveRecord(
            id=primitive_id,
            version=version,
            description=description,
            modes=modes,
            params_schema=params_schema,
            updated_at=now(),
        )
        self._primitives[primitive_id] = created
        return created


class FakeWidgetRepository(WidgetRepositoryProtocol):
    """Dict-backed stub mirroring WidgetRepository API."""

    def __init__(self) -> None:
        self._widgets: dict[UUID, WidgetRecord] = {}

    async def get(self, widget_id: UUID) -> WidgetRecord | None:
        return self._widgets.get(widget_id)

    async def get_many(self, widget_ids: Sequence[UUID]) -> list[WidgetRecord]:
        return [record for widget_id in dict.fromkeys(widget_ids) if (record := self._widgets.get(widget_id))]

    async def lock_for_update(self, widget_id: UUID) -> WidgetRecord | None:
        return self._widgets.get(widget_id)

    async def exclude_if_active(self, widget_id: UUID) -> bool:
        row = self._widgets.get(widget_id)
        if row is None or row.status is not WidgetStatus.ACTIVE:
            return False
        self._widgets[widget_id] = replace(row, status=WidgetStatus.EXCLUDED)
        return True

    async def search_active(self, embedding: list[float], limit: int) -> list[WidgetRecord]:
        return [row for row in self._widgets.values() if row.status is WidgetStatus.ACTIVE][:limit]

    async def get_many_with_main_description(
        self,
        widget_ids: Sequence[UUID],
    ) -> dict[UUID, WidgetWithDescription]:
        return {
            widget_id: WidgetWithDescription(widget=row, description=f"Main description of {widget_id}")
            for widget_id in dict.fromkeys(widget_ids)
            if (row := self._widgets.get(widget_id)) is not None and row.status is WidgetStatus.ACTIVE
        }

    async def create(
        self,
        *,
        kind: WidgetKind,
        primitive_id: str | None = None,
        mode: str | None = None,
        params: dict[str, Any] | None = None,
        source_tsx: str | None = None,
        compiled_js: str | None = None,
        labels: dict[str, str] | None = None,
        format: WidgetFormat | None = None,
        format_version: int | None = None,
        widget_program: dict[str, Any] | None = None,
        version: int = 1,
        created_from_part_id: UUID | None = None,
    ) -> WidgetRecord:
        record = WidgetRecord(
            id=uuid4(),
            kind=kind,
            primitive_id=primitive_id,
            mode=mode,
            params=params,
            source_tsx=source_tsx,
            compiled_js=compiled_js,
            labels=labels,
            format=format,
            format_version=format_version,
            widget_program=widget_program,
            status=WidgetStatus.ACTIVE,
            canonical_id=None,
            version=version,
            created_from_part_id=created_from_part_id,
            created_at=now(),
        )
        self._widgets[record.id] = record
        return record

    async def set_status(self, widget_id: UUID, status: WidgetStatus) -> None:
        row = self._widgets.get(widget_id)
        if row is not None:
            self._widgets[widget_id] = replace(row, status=status)

    async def create_config(
        self,
        *,
        primitive_id: str,
        mode: str,
        params: dict[str, Any],
        version: int,
        created_from_part_id: UUID,
    ) -> UUID:
        record = WidgetRecord(
            id=uuid4(),
            kind=WidgetKind.CONFIG,
            primitive_id=primitive_id,
            mode=mode,
            params=params,
            source_tsx=None,
            compiled_js=None,
            status=WidgetStatus.ACTIVE,
            canonical_id=None,
            version=version,
            created_from_part_id=created_from_part_id,
            created_at=now(),
        )
        self._widgets[record.id] = record
        return record.id

    async def list_active_configs(self, primitive_id: str, mode: str) -> list[WidgetRecord]:
        return [
            row
            for row in self._widgets.values()
            if (
                row.kind is WidgetKind.CONFIG
                and row.primitive_id == primitive_id
                and row.mode == mode
                and row.status is WidgetStatus.ACTIVE
            )
        ]


class FakeWidgetDescriptionRepository(WidgetDescriptionRepositoryProtocol):
    """Dict-backed stub mirroring WidgetDescriptionRepository API."""

    def __init__(self) -> None:
        self._descriptions: dict[UUID, WidgetDescriptionRecord] = {}

    async def create(
        self,
        *,
        widget_id: UUID,
        text: str,
        is_paraphrase: bool,
        embedding: list[float],
    ) -> WidgetDescriptionRecord:
        record = WidgetDescriptionRecord(
            id=uuid4(),
            widget_id=widget_id,
            text=text,
            is_paraphrase=is_paraphrase,
            embedding=embedding,
            created_at=now(),
        )
        self._descriptions[record.id] = record
        return record

    async def list_by_widget(self, widget_id: UUID) -> list[WidgetDescriptionRecord]:
        return [d for d in self._descriptions.values() if d.widget_id == widget_id]

    async def list_batch(self, *, after_id: UUID | None, limit: int) -> list[WidgetDescriptionRecord]:
        ordered = sorted(self._descriptions.values(), key=lambda description: description.id)
        if after_id is not None:
            ordered = [description for description in ordered if description.id > after_id]
        return ordered[:limit]

    async def lock_for_reembedding(self) -> None:
        """The in-memory fake has no transaction lock to acquire."""

    async def set_embedding(self, description_id: UUID, embedding: list[float]) -> None:
        row = self._descriptions.get(description_id)
        if row is not None:
            self._descriptions[description_id] = replace(row, embedding=embedding)


class FakeWidgetUsageRepository(WidgetUsageRepositoryProtocol):
    """Dict-backed stub mirroring WidgetUsageRepository API."""

    def __init__(self) -> None:
        self._usages: dict[tuple[UUID, str], WidgetUsageRecord] = {}
        self.accessible_parts: set[tuple[UUID, UUID]] = set()

    def rows(self) -> list[WidgetUsageRecord]:
        """All stored usages, ordered by their position in the part."""
        return sorted(self._usages.values(), key=lambda record: (record.position, record.directive_ref))

    async def get(self, usage_id: UUID) -> WidgetUsageRecord | None:
        for record in self._usages.values():
            if record.id == usage_id:
                return record
        return None

    async def list_ready_for_part(self, part_id: UUID) -> list[WidgetUsageRecord]:
        return [
            record
            for record in self._usages.values()
            if record.part_id == part_id and record.status is UsageStatus.READY
        ]

    async def find_accessible_part(self, widget_id: UUID, user_id: UUID, part_id: UUID | None) -> UUID | None:
        return next(
            (
                usage.part_id
                for usage in self._usages.values()
                if usage.widget_id == widget_id
                and (user_id, usage.part_id) in self.accessible_parts
                and (part_id is None or part_id == usage.part_id)
            ),
            None,
        )

    async def add_many(self, part_id: UUID, usages: Sequence[WidgetUsageDraft]) -> list[WidgetUsageRecord]:
        created: list[WidgetUsageRecord] = []
        for draft in usages:
            record = WidgetUsageRecord(
                id=uuid4(),
                part_id=part_id,
                widget_id=draft.widget_id,
                directive_ref=draft.directive_ref,
                params=draft.params,
                position=draft.position,
                status=draft.status,
                created_at=now(),
            )
            self._usages[(part_id, draft.directive_ref)] = record
            created.append(record)
        return created

    async def upsert_many(self, part_id: UUID, usages: Sequence[WidgetUsageDraft]) -> list[WidgetUsageRecord]:
        """Upsert by (part_id, directive_ref). Preserves id and created_at on update."""
        records: list[WidgetUsageRecord] = []
        for draft in usages:
            key = (part_id, draft.directive_ref)
            existing = self._usages.get(key)
            if existing is not None:
                # Update existing record, preserving id and created_at
                record = WidgetUsageRecord(
                    id=existing.id,
                    part_id=part_id,
                    widget_id=draft.widget_id,
                    directive_ref=draft.directive_ref,
                    params=draft.params,
                    position=draft.position,
                    status=draft.status,
                    created_at=existing.created_at,
                )
                self._usages[key] = record
                records.append(record)
            else:
                # Create new record
                record = WidgetUsageRecord(
                    id=uuid4(),
                    part_id=part_id,
                    widget_id=draft.widget_id,
                    directive_ref=draft.directive_ref,
                    params=draft.params,
                    position=draft.position,
                    status=draft.status,
                    created_at=now(),
                )
                self._usages[key] = record
                records.append(record)
        return records

    async def set_status(self, usage_id: UUID, status: UsageStatus) -> None:
        for key, record in self._usages.items():
            if record.id == usage_id:
                new_record = replace(record, status=status)
                self._usages[key] = new_record
                break

    async def list_pending(self, part_id: UUID) -> list[WidgetUsageRecord]:
        """Pending usages of one part, ordered by their position in the page."""
        return sorted(
            (
                record
                for record in self._usages.values()
                if record.part_id == part_id and record.status is UsageStatus.PENDING
            ),
            key=lambda record: (record.position, record.directive_ref),
        )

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
        """One row per (part_id, directive_ref), like the ON CONFLICT upsert."""
        key = (part_id, directive_ref)
        existing = self._usages.get(key)
        if existing is None:
            record = WidgetUsageRecord(
                id=uuid4(),
                part_id=part_id,
                widget_id=widget_id,
                directive_ref=directive_ref,
                params=params,
                position=position,
                status=status,
                created_at=now(),
            )
            self._usages[key] = record
            return record
        updated = replace(
            existing,
            widget_id=widget_id,
            params=params,
            position=position,
            status=status,
        )
        self._usages[key] = updated
        return updated


class FakeReportRepository(ReportRepositoryProtocol):
    """Dict-backed stub mirroring ReportRepository API."""

    def __init__(self) -> None:
        self._reports: dict[UUID, ReportRecord] = {}

    async def get_by_widget_and_user(self, widget_id: UUID, user_id: UUID) -> ReportRecord | None:
        for row in self._reports.values():
            if row.widget_id == widget_id and row.user_id == user_id:
                return row
        return None

    async def count_by_widget(self, widget_id: UUID) -> int:
        return len({report.user_id for report in self._reports.values() if report.widget_id == widget_id})

    async def create_if_not_exists(
        self,
        *,
        widget_id: UUID,
        user_id: UUID,
        reason: ReportReason,
        part_id: UUID | None = None,
        comment: str | None = None,
    ) -> ReportRecord | None:
        if await self.get_by_widget_and_user(widget_id, user_id) is not None:
            return None
        record = ReportRecord(
            id=uuid4(),
            widget_id=widget_id,
            user_id=user_id,
            part_id=part_id,
            reason=reason,
            created_at=now(),
            comment=comment,
        )
        self._reports[record.id] = record
        return record
