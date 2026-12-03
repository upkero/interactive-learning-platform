"""Merge candidate contract for library normalization (story 2.8).

``MergeCandidate`` is the immutable view the normalizer passes to the
confirmation model. It is deliberately separate from the search-time
``WidgetCandidate`` (story 2.3) and from the stored ``WidgetRecord``:
the model only needs the fields that affect interchangeability.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.app.contracts.widgets.statuses import WidgetKind


@dataclass(frozen=True, slots=True)
class MergeCandidate:
    """A widget candidate for merge confirmation.

    Fields are exactly what the confirmation prompt needs to decide
    interchangeability. The primary key ``id`` is a UUID object; it is
    stringified only when rendered into the prompt (f-string) and in the
    model response schema (``MergeDecision.widget_ids: list[str]``).
    ``kind``, ``primitive_id`` and ``mode`` come from the widget record
    and are used for grouping (widgets with different ``primitive_id`` or
    ``mode`` never merge). ``description`` is the canonical (main)
    description; ``embedding`` is the vector of that description (not of
    paraphrases). ``usage_count`` is the total number of
    ``widget_usages`` rows for this widget (all statuses), used by the
    canonical-widget rule. ``created_at`` breaks ties when selecting the
    canonical widget (rule: more usages → at equality kind=config →
    earlier ``created_at``). ``params_json`` and ``source_tsx`` are
    optional and may be None.
    """

    id: UUID
    kind: WidgetKind
    primitive_id: str | None
    mode: str | None
    description: str
    embedding: list[float]
    usage_count: int
    created_at: datetime
    params_json: str | None = None
    source_tsx: str | None = None


__all__ = ["MergeCandidate"]
