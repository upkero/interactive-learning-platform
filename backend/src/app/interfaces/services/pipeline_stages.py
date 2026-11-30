"""Ports between story 2.7 and the solver stages it orchestrates."""

from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.requests import QuizGenerationRequest, WidgetResolveRequest
from src.app.contracts.solver.main_pass import MainPassInput, MainPassResult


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
    "QuizGeneratorPort",
    "WidgetResolverPort",
]
