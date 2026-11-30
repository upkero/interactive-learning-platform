"""Bridge from the resolver of story 2.4 to the resolver port of story 2.7.

The two stories speak different contracts:

* story 2.4 answers with ``ResolveOutcome``: a decision, the id of the
  widget and a bag of parameters; the replacement of a widget that could not
  be built is written as ``{"fallback": "image", "image_id": ...}`` or as
  ``{"fallback": "text"}``;
* story 2.7 expects ``WidgetOutcome``: the kind of the widget, the title of
  the slot and the replacement that the reader sees.

The adapter translates one contract into the other. It also keeps the
``widget_usages`` rows away from the resolver: the publisher of story 2.7
writes them in the transaction that publishes the part, so a part is never
left with the usage rows of a page that was not published.
"""

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import JsonValue, TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.pipeline.outcomes import WidgetFallback, WidgetOutcome
from src.app.contracts.pipeline.requests import WidgetResolveRequest
from src.app.contracts.solver.resolve import ResolveOutcome, ResolveRequest
from src.app.contracts.widgets import UsageStatus, WidgetKind, WidgetUsageRecord
from src.app.interfaces.repositories.widgets import WidgetRepositoryProtocol
from src.app.interfaces.services.pipeline_stages import WidgetResolverPort
from src.app.services.progress.messages import render_stage_message
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.resolver import Resolver

logger = logging.getLogger(__name__)

_PARAMS = TypeAdapter(dict[str, JsonValue])
_TITLE_LIMIT = 100


class DeferredUsageWidgetLibrary(WidgetLibrary):
    """Widget library that leaves the usage rows to the publisher.

    The resolver of story 2.4 writes ``widget_usages`` in a transaction of
    its own, before the part is published. The publisher of story 2.7
    writes the same rows together with the content, the status and the
    quota, so the resolver must not write them on its own: otherwise a part
    that fails after the resolution would keep the usage rows of a page
    that was never published, and the quota of the part would be charged
    twice or not at all.

    The resolver ignores the record that ``save_usage`` returns, so the
    placeholder below is never stored anywhere.
    """

    async def save_usage(
        self,
        part_id: UUID,
        outcome: ResolveOutcome,
        position: int = 0,
    ) -> WidgetUsageRecord:
        return WidgetUsageRecord(
            id=uuid4(),
            part_id=part_id,
            widget_id=outcome.widget_id,
            directive_ref=outcome.directive_ref,
            params=outcome.params,
            position=position,
            status=UsageStatus.READY if outcome.status == "ready" else UsageStatus.FALLBACK,
            created_at=datetime.now(UTC),
        )


class WidgetResolverAdapter(WidgetResolverPort):
    """Runs the resolver of story 2.4 behind the port of story 2.7."""

    def __init__(
        self,
        *,
        resolver: Resolver,
        session_factory: async_sessionmaker[AsyncSession],
        widgets_factory: Callable[[AsyncSession], WidgetRepositoryProtocol],
    ) -> None:
        self._resolver = resolver
        self._session_factory = session_factory
        self._widgets_factory = widgets_factory

    async def resolve(self, request: WidgetResolveRequest) -> WidgetOutcome:
        """Resolve one directive and answer with the contract of story 2.7."""
        outcome = await self._resolver.resolve(
            ResolveRequest(
                part_id=request.part_id,
                directive=request.directive,
                image_ids=request.image_ids,
                position=request.position,
                locale=request.locale,
            )
        )
        if outcome.status == "ready":
            return await self._ready(request, outcome)
        return self._fallback(request, outcome)

    async def _ready(self, request: WidgetResolveRequest, outcome: ResolveOutcome) -> WidgetOutcome:
        """Build the slot of a widget that the resolver has built or reused."""
        if outcome.widget_id is None:
            raise RuntimeError(f"Resolver returned a ready outcome without a widget: {outcome.directive_ref}")

        async with self._session_factory() as session:
            records = await self._widgets_factory(session).get_many_with_main_description([outcome.widget_id])
        record = records.get(outcome.widget_id)
        if record is None:
            raise RuntimeError(f"Widget {outcome.widget_id} of {outcome.directive_ref} is not in the library")

        widget = record.widget
        title = _title(record.description, request)
        if widget.kind is WidgetKind.CODE:
            return WidgetOutcome.ready(
                directive=request.directive,
                title=title,
                kind="code",
                widget_id=widget.id,
                params=_params(outcome.params),
            )
        if not widget.primitive_id or not widget.mode:
            raise RuntimeError(f"Config widget {widget.id} has no primitive or no mode")
        return WidgetOutcome.ready(
            directive=request.directive,
            title=title,
            kind="config",
            widget_id=widget.id,
            primitive_id=widget.primitive_id,
            mode=widget.mode,
            params=_params(outcome.params if outcome.params is not None else widget.params),
        )

    def _fallback(self, request: WidgetResolveRequest, outcome: ResolveOutcome) -> WidgetOutcome:
        """Build the slot of a widget that the resolver could not build."""
        fallback = _fallback_content(outcome.params)
        if fallback is not None:
            return WidgetOutcome.fallback_widget(
                directive=request.directive,
                title=request.directive.intent[:_TITLE_LIMIT],
                fallback=fallback,
            )
        return WidgetOutcome.fallback_widget(
            directive=request.directive,
            title=request.directive.intent[:_TITLE_LIMIT],
            fallback=WidgetFallback(
                kind="text",
                text=render_stage_message(request.locale, "widget_error", {}),
            ),
        )


def _fallback_content(params: Mapping[str, Any] | None) -> WidgetFallback | None:
    """The replacement of the resolver, in the shape of story 2.7."""
    if not params:
        return None
    if params.get("fallback") == "image":
        image_id = params.get("image_id")
        if isinstance(image_id, str) and image_id:
            return WidgetFallback(kind="image", image_id=image_id)
    return None


def _params(params: Mapping[str, Any] | None) -> dict[str, JsonValue]:
    """The stored parameters of the widget, as JSON of the public content."""
    if not params:
        return {}
    return _PARAMS.validate_python(dict(params))


def _title(description: str | None, request: WidgetResolveRequest) -> str:
    """The short name of the slot: the description of the widget.

    The description of the widget is a sentence, so only its first line is
    the name of the slot. A widget without a description falls back to the
    intent of the directive.
    """
    lines = (description or "").strip().splitlines()
    name = lines[0].strip() if lines else ""
    if not name:
        name = request.directive.intent.strip()
    return (name or request.directive.ref)[:_TITLE_LIMIT]


__all__ = ["DeferredUsageWidgetLibrary", "WidgetResolverAdapter"]
