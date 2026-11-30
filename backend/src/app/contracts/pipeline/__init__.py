"""Contracts of the story 2.7 part-processing pipeline."""

from src.app.contracts.pipeline.outcomes import (
    FallbackKind,
    QuizOutcome,
    QuizStatus,
    WidgetFallback,
    WidgetKind,
    WidgetOutcome,
    WidgetStatus,
)
from src.app.contracts.pipeline.page_content import (
    CONTENT_SCHEMA_VERSION,
    PageContent,
    PageSection,
    SourceRange,
)
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.quiz_key import quiz_key
from src.app.contracts.pipeline.requests import QuizGenerationRequest, WidgetResolveRequest

__all__ = [
    "CONTENT_SCHEMA_VERSION",
    "FallbackKind",
    "PageContent",
    "PageSection",
    "PartContext",
    "QuizGenerationRequest",
    "QuizOutcome",
    "QuizStatus",
    "SourceRange",
    "WidgetFallback",
    "WidgetKind",
    "WidgetOutcome",
    "WidgetResolveRequest",
    "WidgetStatus",
    "quiz_key",
]
