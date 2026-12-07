"""Protocols of the widget library and report repositories."""

from collections.abc import Sequence
from typing import Any, Protocol
from uuid import UUID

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


class PrimitiveRepositoryProtocol(Protocol):
    """Public API of the primitives catalog access."""

    async def get(self, primitive_id: str) -> PrimitiveRecord | None: ...

    async def list_all(self) -> list[PrimitiveRecord]: ...

    async def upsert(
        self,
        *,
        primitive_id: str,
        version: str,
        description: str,
        modes: list[str],
        params_schema: dict[str, Any],
    ) -> PrimitiveRecord: ...


class WidgetRepositoryProtocol(Protocol):
    """Public API of the widgets table access."""

    async def get(self, widget_id: UUID) -> WidgetRecord | None: ...

    async def get_many(self, widget_ids: Sequence[UUID]) -> list[WidgetRecord]: ...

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
    ) -> WidgetRecord: ...

    async def create_config(
        self,
        *,
        primitive_id: str,
        mode: str,
        params: dict[str, Any],
        version: int,
        created_from_part_id: UUID,
    ) -> UUID: ...

    async def set_status(self, widget_id: UUID, status: WidgetStatus) -> None: ...

    async def lock_for_update(self, widget_id: UUID) -> WidgetRecord | None: ...

    async def exclude_if_active(self, widget_id: UUID) -> bool: ...

    async def search_active(self, embedding: list[float], limit: int) -> list[WidgetRecord]: ...

    async def get_many_with_main_description(
        self,
        widget_ids: Sequence[UUID],
    ) -> dict[UUID, WidgetWithDescription]: ...

    async def list_active_configs(self, primitive_id: str, mode: str) -> list[WidgetRecord]: ...


class WidgetDescriptionRepositoryProtocol(Protocol):
    """Public API of the widget_descriptions table access (write-only)."""

    async def create(
        self,
        *,
        widget_id: UUID,
        text: str,
        is_paraphrase: bool,
        embedding: list[float],
    ) -> WidgetDescriptionRecord: ...

    async def list_by_widget(self, widget_id: UUID) -> list[WidgetDescriptionRecord]: ...

    async def list_batch(self, *, after_id: UUID | None, limit: int) -> list[WidgetDescriptionRecord]: ...

    async def lock_for_reembedding(self) -> None: ...

    async def set_embedding(self, description_id: UUID, embedding: list[float]) -> None: ...


class WidgetUsageRepositoryProtocol(Protocol):
    """Public API of the widget_usages table access."""

    async def get(self, usage_id: UUID) -> WidgetUsageRecord | None: ...

    async def list_ready_for_part(self, part_id: UUID) -> list[WidgetUsageRecord]: ...

    async def find_accessible_part(self, widget_id: UUID, user_id: UUID, part_id: UUID | None) -> UUID | None: ...

    async def add_many(self, part_id: UUID, usages: Sequence[WidgetUsageDraft]) -> list[WidgetUsageRecord]: ...

    async def upsert_many(self, part_id: UUID, usages: Sequence[WidgetUsageDraft]) -> list[WidgetUsageRecord]: ...

    async def set_status(self, usage_id: UUID, status: UsageStatus) -> None: ...

    async def upsert(
        self,
        part_id: UUID,
        directive_ref: str,
        *,
        widget_id: UUID | None,
        params: dict[str, Any] | None,
        position: int,
        status: UsageStatus,
    ) -> WidgetUsageRecord: ...

    async def list_pending(self, part_id: UUID) -> list[WidgetUsageRecord]:
        """Pending usages of one part, ordered by their position in the page."""
        ...


class ReportRepositoryProtocol(Protocol):
    """Public API of the reports table access."""

    async def get_by_widget_and_user(self, widget_id: UUID, user_id: UUID) -> ReportRecord | None: ...

    async def count_by_widget(self, widget_id: UUID) -> int: ...

    async def create_if_not_exists(
        self,
        *,
        widget_id: UUID,
        user_id: UUID,
        reason: ReportReason,
        part_id: UUID | None = None,
        comment: str | None = None,
    ) -> ReportRecord | None: ...
