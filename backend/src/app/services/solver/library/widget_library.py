"""WidgetLibrary: facade over widget repositories (story 2.4)."""

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.solver.resolve import ResolveOutcome
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.widgets import (
    UsageStatus,
    WidgetDescriptionRecord,
    WidgetFormat,
    WidgetKind,
    WidgetRecord,
    WidgetUsageDraft,
    WidgetUsageRecord,
)
from src.app.interfaces.repositories.widgets import (
    PrimitiveRepositoryProtocol,
    WidgetDescriptionRepositoryProtocol,
    WidgetRepositoryProtocol,
    WidgetUsageRepositoryProtocol,
)

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


def params_equal(a: Any, b: Any) -> bool:
    """Compare params with ±5% tolerance for numbers, exact for strings/arrays/bools.

    Imported from deduplicator for convenience and backward compatibility.
    """
    from src.app.services.solver.resolver.deduplicator import params_equal as _params_equal

    return _params_equal(a, b)


class WidgetLibrary:
    """Facade for widget library operations: save, deduplicate, describe, usage."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        widget_repo: Callable[[AsyncSession], WidgetRepositoryProtocol],
        widget_desc_repo: Callable[[AsyncSession], WidgetDescriptionRepositoryProtocol],
        widget_usage_repo: Callable[[AsyncSession], WidgetUsageRepositoryProtocol],
        primitive_repo: Callable[[AsyncSession], PrimitiveRepositoryProtocol],
    ) -> None:
        self._session_factory = session_factory
        self._widget_repo = widget_repo
        self._widget_desc_repo = widget_desc_repo
        self._widget_usage_repo = widget_usage_repo
        self._primitive_repo = primitive_repo

    async def save_config(
        self,
        config: ValidConfig,
        *,
        part_id: UUID,
    ) -> tuple[UUID, bool]:
        """Save or deduplicate a widget configuration.

        Returns (widget_id, created_new). Uses advisory lock on (primitive_id, mode).
        """
        async with self._session_factory() as session, session.begin():
            lock_key = f"widget:{config.primitive_id}:{config.mode}"
            await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(lock_key))))

            widget_repo = self._widget_repo(session)

            # Check for existing active widget with same params
            for existing in await widget_repo.list_active_configs(config.primitive_id, config.mode):
                if params_equal(existing.params, config.params):
                    logger.info(
                        "Deduplicated widget: existing=%s, primitive=%s, mode=%s",
                        existing.id,
                        config.primitive_id,
                        config.mode,
                    )
                    return existing.id, False

            # Create new widget
            widget_id = await widget_repo.create_config(
                primitive_id=config.primitive_id,
                mode=config.mode,
                params=config.params,
                version=config.primitive_version,
                created_from_part_id=part_id,
            )
            logger.info(
                "Created new widget: id=%s, primitive=%s, mode=%s",
                widget_id,
                config.primitive_id,
                config.mode,
            )
            return widget_id, True

    async def save_code(
        self,
        *,
        primitive_id: str | None,
        mode: str | None,
        params: dict[str, Any],
        source_tsx: str | None,
        compiled_js: str | None,
        labels: dict[str, str] | None = None,
        version: int,
        part_id: UUID,
        widget_program: dict[str, object] | None = None,
    ) -> UUID:
        """Save a code widget (no deduplication; normalization in 2.8)."""
        async with self._session_factory() as session, session.begin():
            widget_repo = self._widget_repo(session)
            widget_record = await widget_repo.create(
                kind=WidgetKind.CODE,
                primitive_id=primitive_id,
                mode=mode,
                params=params,
                source_tsx=source_tsx,
                compiled_js=compiled_js,
                format=WidgetFormat.GRASP_JSON if widget_program is not None else None,
                format_version=2 if widget_program is not None else None,
                widget_program=widget_program,
                labels=labels,
                version=version,
                created_from_part_id=part_id,
            )
            return widget_record.id

    async def add_descriptions(
        self,
        widget_id: UUID,
        description: str,
        paraphrases: list[str],
        embeddings: list[list[float]],
    ) -> list[WidgetDescriptionRecord]:
        """Write one complete index per widget, including on concurrent retries."""
        if len(embeddings) != 1 + len(paraphrases):
            raise ValueError("Expected 1 + len(paraphrases) embeddings")

        async with self._session_factory() as session, session.begin():
            lock_key = f"widget-descriptions:{widget_id}"
            await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(lock_key))))
            desc_repo = self._widget_desc_repo(session)
            existing = await desc_repo.list_by_widget(widget_id)
            if existing:
                return sorted(existing, key=lambda record: record.is_paraphrase)

            # Main description
            main_record = await desc_repo.create(
                widget_id=widget_id,
                text=description,
                is_paraphrase=False,
                embedding=embeddings[0],
            )

            # Paraphrases
            paraphrase_records = []
            for i, para in enumerate(paraphrases):
                record = await desc_repo.create(
                    widget_id=widget_id,
                    text=para,
                    is_paraphrase=True,
                    embedding=embeddings[i + 1],
                )
                paraphrase_records.append(record)

            return [main_record, *paraphrase_records]

    async def unindexed_config(self, widget_id: UUID) -> ValidConfig | None:
        """Read the persisted configuration when it still needs descriptions."""
        async with self._session_factory() as session:
            if await self._widget_desc_repo(session).list_by_widget(widget_id):
                return None
            widget = await self._widget_repo(session).get(widget_id)
            if widget is None or widget.kind is not WidgetKind.CONFIG or widget.primitive_id is None:
                return None
            return ValidConfig(
                primitive_id=widget.primitive_id,
                mode=widget.mode or "",
                params=widget.params or {},
                primitive_version=widget.version,
            )

    async def save_usage(
        self,
        part_id: UUID,
        outcome: ResolveOutcome,
        position: int = 0,
    ) -> WidgetUsageRecord:
        """Upsert widget_usage by (part_id, directive_ref). Repeats don't create new rows."""

        async with self._session_factory() as session, session.begin():
            usage_repo = self._widget_usage_repo(session)

            # Convert status from ResolveOutcome's literal to UsageStatus
            status = UsageStatus.READY if outcome.status == "ready" else UsageStatus.FALLBACK

            draft = WidgetUsageDraft(
                directive_ref=outcome.directive_ref,
                widget_id=outcome.widget_id,
                status=status,
                params=outcome.params,
                position=position,
            )

            records = await usage_repo.upsert_many(part_id, [draft])
            return records[0]

    async def list_active_configs(self, primitive_id: str, mode: str) -> list[WidgetRecord]:
        """List active widgets for a primitive+mode (for deduplication)."""
        async with self._session_factory() as session:
            widget_repo = self._widget_repo(session)
            return await widget_repo.list_active_configs(primitive_id, mode)


__all__ = ["WidgetLibrary"]
