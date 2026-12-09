"""Adapter that turns the story 2.6 generator into a pipeline port."""

from typing import Protocol

from pydantic import JsonValue, TypeAdapter

from src.app.contracts.pipeline.outcomes import QuizOutcome
from src.app.contracts.pipeline.requests import QuizGenerationRequest
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.interfaces.services.pipeline_stages import QuizGeneratorPort
from src.app.services.solver.quizzes.quiz_generator import QuizGenerationResult, QuizGenerator
from src.app.services.solver.quizzes.views import answer_view, public_view

_JSON_OBJECT = TypeAdapter(dict[str, JsonValue])


class QuizGeneratorBackend(Protocol):
    """The part of story 2.6 the pipeline needs."""

    async def generate(
        self,
        directive: MainPassDirective,
        context: QuizGenerationContext,
    ) -> QuizGenerationResult: ...


class QuizGeneratorAdapter(QuizGeneratorPort):
    """Wraps the real 2.6 generator and converts its result to a 2.7 outcome."""

    def __init__(self, generator: QuizGeneratorBackend) -> None:
        self._generator = generator

    async def generate(self, request: QuizGenerationRequest) -> QuizOutcome:
        """Generate a quiz and return a QuizOutcome with an explicit status."""
        directive = request.directive
        result: QuizGenerationResult = await self._generator.generate(directive, request.context)

        if result.outcome == "dropped" or result.quiz is None:
            return QuizOutcome.dropped(directive_ref=directive.ref, key=request.quiz_key, reason=result.reason)

        quiz = result.quiz
        return QuizOutcome.ready(
            directive_ref=directive.ref,
            key=request.quiz_key,
            public=_JSON_OBJECT.validate_python(public_view(quiz)),
            answer=_JSON_OBJECT.validate_python(answer_view(quiz)),
        )


def create_quiz_generator_port(generator: QuizGenerator) -> QuizGeneratorPort:
    """Factory to create a QuizGeneratorPort."""
    return QuizGeneratorAdapter(generator=generator)


__all__ = ["QuizGeneratorAdapter", "QuizGeneratorBackend", "create_quiz_generator_port"]
