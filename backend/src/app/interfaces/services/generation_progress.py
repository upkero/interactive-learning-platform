"""Publisher for transient stages and durable terminal progress."""

from typing import Protocol

from src.app.interfaces.services.progress_notifier import DurableProgressPublisher, ProgressNotifier


class GenerationProgressNotifier(ProgressNotifier, DurableProgressPublisher, Protocol):
    pass
