"""One planned generation part."""

from dataclasses import dataclass
from typing import NamedTuple


class PartSourceRange(NamedTuple):
    """One verbatim fragment in the part and its half-open range in parsed.md."""

    part_start: int
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class PartPlan:
    index: int
    title: str
    topic_ids: tuple[str, ...]
    spans: tuple[tuple[int, int], ...]
    tokens: int
    markdown: str
    source_ranges: tuple[PartSourceRange, ...] = ()
