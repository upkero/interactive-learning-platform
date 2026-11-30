"""Finish the widget slots that missed the first deadline (story 2.7.4).

The pipeline of story 2.7.1 publishes a part even when a widget did not
make the shared budget: such a slot is stored as ``pending`` together with
the serialized directive. This service takes those pending slots, runs the
resolver again with a fresh deadline and replaces the slot in the published
page. The quota is not touched: the part was already charged.
"""

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.pipeline.outcomes import WidgetFallback, WidgetOutcome
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.requests import WidgetResolveRequest
from src.app.contracts.solver.main_pass import DirectiveKind, MainPassDirective
from src.app.contracts.widgets import WidgetUsageRecord
from src.app.core.settings.pipeline import PipelineSettings
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol
from src.app.interfaces.repositories.widgets import WidgetUsageRepositoryProtocol
from src.app.interfaces.services.pipeline_stages import PartContextLoaderPort, WidgetResolverPort
from src.app.interfaces.services.progress_notifier import ProgressNotifier
from src.app.services.progress.messages import render_stage_message
from src.app.services.progress.progress_notifier import PipelineProgressNotifier
from src.app.services.solver.pipeline.widget_usages import write_usage

logger = logging.getLogger(__name__)

ATTEMPTS_KEY = "attempts"


@dataclass(frozen=True, slots=True)
class FinishResult:
    """What one finish run did with the pending widgets of a part."""

    ready: int = 0
    failed: int = 0
    pending: int = 0


class PendingWidgetFinisher:
    """Re-resolves the widget slots that are still pending after the publish."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts_factory: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        usages_factory: Callable[[AsyncSession], WidgetUsageRepositoryProtocol],
        context_loader: PartContextLoaderPort,
        widget_resolver: WidgetResolverPort,
        notifier: ProgressNotifier,
        settings: PipelineSettings,
    ) -> None:
        self._session_factory = session_factory
        self._parts_factory = parts_factory
        self._usages_factory = usages_factory
        self._context_loader = context_loader
        self._widget_resolver = widget_resolver
        self._notifier = notifier
        self._settings = settings
        self._pipeline_notifier = PipelineProgressNotifier(notifier)

    async def finish(self, part_id: UUID) -> FinishResult:
        """Finish the pending widgets of one part.

        Returns how many slots became ready, how many fell back and how many
        stay pending for another attempt. A part without pending slots is a
        no-op.
        """
        deadline = asyncio.get_running_loop().time() + self._settings.widget_deadline_seconds

        async with self._session_factory() as session, session.begin():
            usages = await self._usages_factory(session).list_pending(part_id)
            if not usages or not await self._parts_factory(session).mark_pending_widget_activity(part_id):
                return FinishResult()

        context = await self._context_loader.load(part_id)
        outcomes: dict[str, WidgetOutcome] = {}
        for usage in usages:
            outcomes[usage.directive_ref] = await self._resolve(usage, part_id, deadline, context)

        return await self._apply(part_id, usages, outcomes, context)

    async def _resolve(
        self,
        usage: WidgetUsageRecord,
        part_id: UUID,
        deadline: float,
        context: PartContext,
    ) -> WidgetOutcome:
        """Run the resolver once with the fresh deadline of this run."""
        locale = context.locale
        directive = _directive(usage)
        if directive is None:
            logger.warning("widget.directive_unreadable", extra={"ref": usage.directive_ref})
            return WidgetOutcome.fallback_widget(
                directive=_empty_directive(usage.directive_ref),
                title=usage.directive_ref,
                fallback=WidgetFallback(
                    kind="text",
                    text=render_stage_message(locale, "widget_error", {}),
                ),
            )
        try:
            async with asyncio.timeout_at(deadline):
                return await self._widget_resolver.resolve(
                    WidgetResolveRequest(
                        part_id=part_id,
                        directive=directive,
                        position=usage.position,
                        image_ids={image.alias: image.id for image in context.images},
                        locale=locale,
                    )
                )
        except TimeoutError:
            logger.warning("widget.retry_timeout", extra={"ref": usage.directive_ref})
            return WidgetOutcome.pending(
                directive=directive,
                title=directive.intent[:100],
                fallback=WidgetFallback(
                    kind="text",
                    text=render_stage_message(locale, "widget_timeout", {}),
                ),
            )
        except Exception:
            logger.exception("widget.retry_failed", extra={"ref": usage.directive_ref})
            return WidgetOutcome.fallback_widget(
                directive=directive,
                title=directive.intent[:100],
                fallback=WidgetFallback(
                    kind="text",
                    text=render_stage_message(locale, "widget_error", {}),
                ),
            )

    async def _apply(
        self,
        part_id: UUID,
        usages: list[WidgetUsageRecord],
        outcomes: Mapping[str, WidgetOutcome],
        context: PartContext,
    ) -> FinishResult:
        """Write the new slots and the new usage rows under the part lock."""
        ready = failed = pending = 0
        applied: list[WidgetUsageRecord] = []
        async with self._session_factory() as session, session.begin():
            parts = self._parts_factory(session)
            part = await parts.lock(part_id)
            if part is None or part.status is not PartStatus.PUBLISHED:
                logger.info("widget.skip_finish", extra={"part_id": str(part_id)})
                return FinishResult()

            content = dict(part.content or {})
            slots = dict(_mapping(content.get("widgets")))
            usages_repo = self._usages_factory(session)

            # Another finish run may have resolved the slot while this one was
            # waiting for the lock, so the pending rows are re-read under it.
            still_pending = {usage.directive_ref for usage in await usages_repo.list_pending(part_id)}

            for usage in usages:
                if usage.directive_ref not in still_pending:
                    logger.info("widget.skip_finish", extra={"ref": usage.directive_ref})
                    continue
                outcome = outcomes[usage.directive_ref]
                if outcome.status == "ready":
                    slots[usage.directive_ref] = outcome.to_content()
                    await write_usage(usages_repo, part_id, usage.directive_ref, outcome, usage.position)
                    applied.append(usage)
                    ready += 1
                    continue
                attempts = _attempts(usage) + 1
                if outcome.status == "pending" and attempts < self._settings.pending_retry_limit:
                    # Another attempt is allowed: the slot keeps its fallback.
                    slots[usage.directive_ref] = outcome.to_content()
                    await write_usage(
                        usages_repo,
                        part_id,
                        usage.directive_ref,
                        outcome,
                        usage.position,
                        attempts=attempts,
                    )
                    pending += 1
                    continue
                fallback = _fallback_outcome(outcome)
                slots[usage.directive_ref] = fallback.to_content()
                await write_usage(usages_repo, part_id, usage.directive_ref, fallback, usage.position)
                failed += 1

            content["widgets"] = slots
            await parts.update_content(part_id, content)

        for usage in applied:
            outcome = outcomes[usage.directive_ref]
            await self._pipeline_notifier.widget_ready(
                document_id=context.document_id,
                part_id=part_id,
                locale=context.locale,
                part_name=str(context.part_number),
                widget_ref=usage.directive_ref,
                title=outcome.title,
                status="ready",
            )
        return FinishResult(ready=ready, failed=failed, pending=pending)


def _mapping(value: JsonValue | None) -> Mapping[str, JsonValue]:
    """The stored widgets object; anything else is treated as empty."""
    if isinstance(value, dict):
        return value
    return {}


def _attempts(usage: WidgetUsageRecord) -> int:
    params = usage.params or {}
    value = params.get(ATTEMPTS_KEY, 0)
    return value if isinstance(value, int) else 0


def _fallback_outcome(outcome: WidgetOutcome) -> WidgetOutcome:
    """The final replacement of a slot that stayed pending."""
    if outcome.status == "fallback":
        return outcome
    return WidgetOutcome.fallback_widget(
        directive=outcome.directive,
        title=outcome.title,
        fallback=outcome.fallback or WidgetFallback(kind="text", text="Widget error"),
    )


def _empty_directive(ref: str) -> MainPassDirective:
    return MainPassDirective(ref=ref, kind="widget", intent="", source_span="")


def _directive(usage: WidgetUsageRecord) -> MainPassDirective | None:
    """Rebuild the directive that the publisher stored in the usage params."""
    params = usage.params or {}
    payload = params.get("directive")
    if not isinstance(payload, dict):
        return None
    raw: Mapping[str, Any] = payload
    try:
        return MainPassDirective(
            ref=str(raw["ref"]),
            kind=cast(DirectiveKind, raw["kind"]),
            intent=str(raw["intent"]),
            source_span=str(raw["source_span"]),
            primitive_hint=raw.get("primitive_hint"),
            mode_hint=raw.get("mode_hint"),
            params_hint=raw.get("params_hint"),
            image_id=raw.get("image_id"),
        )
    except (KeyError, TypeError):
        return None


__all__ = ["ATTEMPTS_KEY", "FinishResult", "PendingWidgetFinisher"]
