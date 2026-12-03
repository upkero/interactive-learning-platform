"""Outcome of one recovery attempt."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.app.contracts.progress.event import ProgressEvent


@dataclass(frozen=True, slots=True)
class RecoveryOutcome:
    """What recovery changed and any requeue events to publish after commit."""

    requeued: bool = False
    failed: bool = False
    events: tuple[ProgressEvent, ...] = ()
