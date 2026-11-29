"""Output contracts of the widget resolver (story 2.4).

The resolver turns a widget directive into a concrete WidgetUsage row.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from src.app.contracts.solver.degradation import Degradation
from src.app.contracts.solver.main_pass import MainPassDirective

ResolveDecision = Literal["reused", "configured", "generated", "fallback"]


@dataclass(frozen=True, slots=True)
class ResolveRequest:
    """One widget directive with context needed for resolution.

    ``image_ids`` maps the image aliases used by the main pass to the real
    ``images.id`` values; the fallback uses it to decide whether the
    directive may fall back to the original picture. ``position`` is the
    index of the directive inside the part and is stored in ``widget_usages``.
    ``locale`` is the language of the labels of a generated widget; it
    defaults to the locale of the user (``ru`` in this application).
    """

    part_id: UUID
    directive: MainPassDirective
    image_ids: Mapping[str, UUID] = field(default_factory=dict)
    position: int = 0
    locale: str = "ru"


@dataclass(frozen=True, slots=True)
class ResolveOutcome:
    """Result of resolving one widget directive."""

    directive_ref: str
    decision: ResolveDecision
    status: Literal["ready", "fallback"]
    widget_id: UUID | None
    params: dict[str, object]
    degradations: tuple[Degradation, ...] = ()
    deduplicated: bool = False


__all__ = ["ResolveDecision", "ResolveOutcome", "ResolveRequest"]
