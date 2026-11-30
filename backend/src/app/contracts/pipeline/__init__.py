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
from src.app.contracts.pipeline.ports import (
    MainPassPort,
    PageAssemblerPort,
    PartContextLoaderPort,
    PartPublisherPort,
    QuizGenerationRequest,
    QuizGeneratorPort,
    WidgetResolveRequest,
    WidgetResolverPort,
)
from src.app.contracts.pipeline.quiz_key import quiz_key

__all__ = [
    "CONTENT_SCHEMA_VERSION",
    "FallbackKind",
    "MainPassPort",
    "PageAssemblerPort",
    "PageContent",
    "PageSection",
    "PartContext",
    "PartContextLoaderPort",
    "PartPublisherPort",
    "QuizGenerationRequest",
    "QuizGeneratorPort",
    "QuizOutcome",
    "QuizStatus",
    "SourceRange",
    "WidgetFallback",
    "WidgetKind",
    "WidgetOutcome",
    "WidgetResolveRequest",
    "WidgetResolverPort",
    "WidgetStatus",
    "quiz_key",
]
