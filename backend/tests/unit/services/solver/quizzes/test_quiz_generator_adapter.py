"""Unit tests of the story 2.6 to 2.7 quiz adapter."""

from typing import cast
from uuid import uuid4

import pytest

from src.app.contracts.pipeline.requests import QuizGenerationRequest
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective, ReaderProfile
from src.app.services.solver.quizzes.quiz_generator import QuizGenerationResult
from src.app.services.solver.quizzes.quiz_generator_adapter import QuizGeneratorAdapter, QuizGeneratorBackend
from src.app.services.solver.quizzes.schemas import Option, SingleChoiceQuiz

pytestmark = pytest.mark.unit


class _StubGenerator:
    """Returns a prepared 2.6 result and records the received context."""

    def __init__(self, result: QuizGenerationResult) -> None:
        self.result = result
        self.calls: list[tuple[MainPassDirective, QuizGenerationContext]] = []

    async def generate(
        self,
        directive: MainPassDirective,
        context: QuizGenerationContext,
    ) -> QuizGenerationResult:
        self.calls.append((directive, context))
        return self.result


def _quiz() -> SingleChoiceQuiz:
    return SingleChoiceQuiz(
        prompt="Что такое ACK?",
        explanation="ACK подтверждает получение сегмента.",
        options=[
            Option(id="a", text="Подтверждение", why_wrong=None),
            Option(id="b", text="Запрос", why_wrong="SYN запрашивает соединение."),
            Option(id="c", text="Ошибка", why_wrong="RST сбрасывает соединение."),
        ],
        correct_id="a",
    )


def _request() -> QuizGenerationRequest:
    part_id = uuid4()
    directive = MainPassDirective(ref="q1", kind="quiz", intent="Что такое ACK?", source_span="ACK")
    context = QuizGenerationContext(
        source_fragment="ACK",
        profile=ReaderProfile(level="intermediate", goal="understand", depth="standard"),
        quiz_key="abcdef012345",
        key_terms=("ACK",),
        document_id=uuid4(),
        part_id=part_id,
    )
    return QuizGenerationRequest(
        part_id=part_id,
        directive=directive,
        quiz_key=context.quiz_key,
        quiz_index=3,
        context=context,
    )


async def test_kept_quiz_becomes_a_ready_outcome_with_the_request_key() -> None:
    request = _request()
    generator = _StubGenerator(QuizGenerationResult(quiz=_quiz(), outcome="kept", reason="verified"))
    adapter = QuizGeneratorAdapter(generator=generator)

    outcome = await adapter.generate(request)

    assert outcome.status == "ready"
    assert outcome.directive_ref == "q1"
    assert outcome.key == request.quiz_key
    assert outcome.public == {
        "type": "single_choice",
        "prompt": "Что такое ACK?",
        "options": [
            {"id": "a", "text": "Подтверждение"},
            {"id": "b", "text": "Запрос"},
            {"id": "c", "text": "Ошибка"},
        ],
    }
    assert outcome.answer["correct_id"] == "a"
    assert outcome.answer["explanation"] == "ACK подтверждает получение сегмента."
    assert outcome.answer["why_wrong"] == {
        "b": "SYN запрашивает соединение.",
        "c": "RST сбрасывает соединение.",
    }


async def test_rewritten_quiz_is_still_ready() -> None:
    request = _request()
    generator = _StubGenerator(QuizGenerationResult(quiz=_quiz(), outcome="rewritten", reason="repaired"))
    adapter = QuizGeneratorAdapter(generator=generator)

    outcome = await adapter.generate(request)

    assert outcome.status == "ready"
    assert outcome.key == request.quiz_key


async def test_dropped_quiz_becomes_a_dropped_outcome_with_the_key() -> None:
    request = _request()
    generator = _StubGenerator(QuizGenerationResult(quiz=None, outcome="dropped", reason="ambiguous"))
    adapter = QuizGeneratorAdapter(generator=generator)

    outcome = await adapter.generate(request)

    assert outcome.status == "dropped"
    assert outcome.directive_ref == "q1"
    assert outcome.key == request.quiz_key
    assert outcome.public == {}
    assert outcome.answer == {}


async def test_result_without_a_quiz_is_treated_as_dropped() -> None:
    request = _request()
    generator = _StubGenerator(QuizGenerationResult(quiz=None, outcome="kept", reason="empty"))
    adapter = QuizGeneratorAdapter(generator=generator)

    outcome = await adapter.generate(request)

    assert outcome.status == "dropped"


async def test_adapter_passes_the_directive_and_the_context_unchanged() -> None:
    request = _request()
    generator = _StubGenerator(QuizGenerationResult(quiz=_quiz(), outcome="kept", reason="verified"))
    adapter = QuizGeneratorAdapter(generator=generator)

    await adapter.generate(request)

    directive, context = generator.calls[0]
    assert directive is request.directive
    assert context is request.context
    assert context.quiz_key == request.quiz_key


async def test_generator_errors_are_not_swallowed_by_the_adapter() -> None:
    class _BrokenGenerator:
        async def generate(
            self,
            directive: MainPassDirective,
            context: QuizGenerationContext,
        ) -> QuizGenerationResult:
            raise RuntimeError("llm is down")

    adapter = QuizGeneratorAdapter(generator=cast(QuizGeneratorBackend, _BrokenGenerator()))

    with pytest.raises(RuntimeError, match="llm is down"):
        await adapter.generate(_request())
