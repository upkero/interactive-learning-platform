"""Ports between story 2.7 and the solver stages it orchestrates."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective, MainPassInput, MainPassResult


@dataclass(frozen=True, slots=True)
class WidgetResolveRequest:
    """One widget directive submitted to the story 2.4 resolver.

    ``position`` is the index of the directive inside the part and is stored
    with the usage of the widget. ``image_ids`` maps the image aliases of the
    part to the real ``images.id`` values: the resolver needs them to decide
    whether the directive may fall back to the original picture.
    ``locale`` is the language of the replacement shown to the reader.
    """

    part_id: UUID
    directive: MainPassDirective
    position: int = 0
    image_ids: Mapping[str, UUID] = field(default_factory=dict)
    locale: str = "ru"


@dataclass(frozen=True, slots=True)
class QuizGenerationRequest:
    """One quiz directive submitted to the story 2.6 generator."""

    part_id: UUID
    directive: MainPassDirective
    quiz_key: str
    quiz_index: int
    context: QuizGenerationContext


class PartContextLoaderPort(Protocol):
    async def load(self, part_id: UUID) -> PartContext: ...


class MainPassPort(Protocol):
    async def run(self, payload: MainPassInput) -> MainPassResult: ...


class WidgetResolverPort(Protocol):
    async def resolve(self, request: WidgetResolveRequest) -> WidgetOutcome: ...


class QuizGeneratorPort(Protocol):
    async def generate(self, request: QuizGenerationRequest) -> QuizOutcome: ...


class PageAssemblerPort(Protocol):
    def assemble(
        self,
        context: PartContext,
        result: MainPassResult,
        widgets: Mapping[str, WidgetOutcome],
        quizzes: Mapping[str, QuizOutcome],
    ) -> PageContent: ...


class PartPublisherPort(Protocol):
    async def publish(
        self,
        context: PartContext,
        content: PageContent,
        widgets: Mapping[str, WidgetOutcome],
        directive_positions: Mapping[str, int],
    ) -> bool: ...


__all__ = [
    "MainPassPort",
    "PageAssemblerPort",
    "PartContextLoaderPort",
    "PartPublisherPort",
    "QuizGenerationRequest",
    "QuizGeneratorPort",
    "WidgetResolveRequest",
    "WidgetResolverPort",
]
