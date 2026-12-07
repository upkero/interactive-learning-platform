"""An event and its stable delivery identity."""

from dataclasses import dataclass
from uuid import UUID

from src.app.contracts.progress.event import ProgressEvent


@dataclass(frozen=True, slots=True)
class PendingProgress:
    id: int
    generation_start_index: int
    event_id: UUID
    event: ProgressEvent
