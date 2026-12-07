"""One localized progress event ready for SSE delivery."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StreamEntry:
    id: str
    type: str
    data: str
