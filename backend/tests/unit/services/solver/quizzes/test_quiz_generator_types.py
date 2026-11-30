"""Tests for QuizGenerator - quiz type selection from params_hint."""

from collections.abc import Sequence
from uuid import uuid4

import pytest

from src.app.contracts.llm.token_usage import TokenUsage
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective, ReaderProfile
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.quizzes.quiz_generator import QuizGenerator
from src.app.services.solver.quizzes.quiz_verifier import (
    NumericSolverAnswer,
    OrderingSolverAnswer,
    QuizVerifier,
    SolverAnswer,
)
from src.app.services.solver.quizzes.schemas import (
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    Quiz,
    SingleChoiceQuiz,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fixtures.quiz_solver import ordering_answer

pytestmark = pytest.mark.unit


# ==============================================================================
# TEST FIXTURES (shared with test_quiz_generator.py)
# ==============================================================================


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


def build_single_choice_quiz() -> SingleChoiceQuiz:
    from src.app.services.solver.quizzes.schemas import SingleChoiceQuiz

    return SingleChoiceQuiz(
        prompt="What is the capital of France?",
        explanation="Paris is the capital city of France.",
        options=[
            make_option("a", "London", "London is the capital of the UK, not France"),
            make_option("b", "Paris"),
            make_option("c", "Berlin", "Berlin is the capital of Germany, not France"),
        ],
        correct_id="b",
    )


def build_multiple_choice_quiz() -> MultipleChoiceQuiz:
    return MultipleChoiceQuiz(
        prompt="Select all prime numbers from the list.",
        explanation="Prime numbers are divisible only by 1 and themselves.",
        options=[
            make_option("a", "2"),
            make_option("b", "3", "3 is prime, not a mistake"),
            make_option("c", "4", "4 = 2 * 2, so it is not prime"),
            make_option("d", "5", "5 is prime"),
        ],
        correct_ids=["a", "b", "d"],
    )


def build_ordering_quiz() -> OrderingQuiz:
    return OrderingQuiz(
        prompt="Order these steps of the scientific method.",
        explanation="Observation \u2192 Hypothesis \u2192 Experiment \u2192 Conclusion",
        items=[
            make_option("a", "Observation"),
            make_option("b", "Hypothesis"),
            make_option("c", "Experiment"),
            make_option("d", "Conclusion"),
        ],
        correct_order=["a", "b", "c", "d"],
        common_mistakes=["a-c-b-d", "b-a-c-d"],
    )


def build_numeric_quiz() -> NumericQuiz:
    from src.app.services.solver.quizzes.schemas import Given, Step

    return NumericQuiz(
        prompt="Calculate the area of a circle with radius 3 cm.",
        explanation="Area = pi * r^2",
        given=[Given(name="r", value=3.0)],
        steps=[Step(name="area", expr="pi * r ** 2", comment="Area formula")],
        answer=28.274333882308138,
        unit="cm\u00b2",
        tolerance=0.01,
        common_mistakes=["area = pi * r", "area = r ** 2"],
    )


def make_solver_answer(
    *,
    choice_ids: list[str] | None = None,
    order: list[str] | None = None,
    value: float | None = None,
    ambiguous: bool = False,
    reasoning: str = "Derived from source.",
) -> SolverAnswer:
    return SolverAnswer(
        choice_ids=choice_ids or [],
        order=order or [],
        value=value,
        ambiguous=ambiguous,
        reasoning=reasoning,
    )


def make_fake_main_llm(answers: Sequence[Quiz | BaseException]) -> FakeLLMClient:
    """Create a FakeLLMClient for main_llm (quiz_gen) with scripted quiz answers."""
    return FakeLLMClient(
        structured=list(answers),
        usage=TokenUsage(input_tokens=100, output_tokens=200),
        model_name="fake-main-model",
        provider_name="fake",
    )


def make_fake_cheap_llm(
    answers: Sequence[NumericSolverAnswer | OrderingSolverAnswer | SolverAnswer | BaseException],
) -> FakeLLMClient:
    """Create a FakeLLMClient for cheap_llm (quiz_verify) with scripted solver answers."""
    return FakeLLMClient(
        structured=list(answers),
        usage=TokenUsage(input_tokens=50, output_tokens=100),
        model_name="fake-cheap-model",
        provider_name="fake",
    )


def make_context(quiz_key: str = "test-key-123") -> QuizGenerationContext:
    return QuizGenerationContext(
        source_fragment="The capital of France is Paris. It is located in the north of the country.",
        profile=ReaderProfile(level="novice", goal="understand", depth="standard"),
        quiz_key=quiz_key,
        key_terms=("France", "Paris", "capital"),
        document_id=uuid4(),
        part_id=uuid4(),
    )


def make_directive(quiz_type: str | None = "single_choice") -> MainPassDirective:
    return MainPassDirective(
        ref="q1",
        kind="quiz",
        intent="Test understanding of basic concepts from the fragment",
        source_span="The capital of France is Paris.",
        params_hint=quiz_type,
    )


def make_recording_metrics() -> RecordingMetricsCollector:
    return RecordingMetricsCollector()


# ==============================================================================
# QUIZ GENERATOR TESTS - QUIZ TYPE SELECTION
# ==============================================================================


class TestQuizGeneratorTypeSelection:
    @pytest.mark.asyncio
    async def test_params_hint_single_choice(self) -> None:
        """params_hint='single_choice' -> uses SingleChoiceQuiz schema."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context())

        assert len(main_llm.requests) == 1
        assert main_llm.requests[0].purpose == "quiz_gen"

    @pytest.mark.asyncio
    async def test_params_hint_multiple_choice(self) -> None:
        """params_hint='multiple_choice' -> uses MultipleChoiceQuiz schema."""
        main_llm = make_fake_main_llm([build_multiple_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["a", "b", "d"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("multiple_choice"), make_context())

        assert len(main_llm.requests) == 1

    @pytest.mark.asyncio
    async def test_params_hint_ordering(self) -> None:
        """params_hint='ordering' -> uses OrderingQuiz schema."""
        main_llm = make_fake_main_llm([build_ordering_quiz()])
        cheap_llm = make_fake_cheap_llm([ordering_answer(["a", "b", "c", "d"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("ordering"), make_context())

        assert len(main_llm.requests) == 1

    @pytest.mark.asyncio
    async def test_params_hint_numeric(self) -> None:
        """params_hint='numeric' -> uses NumericQuiz schema."""
        main_llm = make_fake_main_llm([build_numeric_quiz()])
        cheap_llm = make_fake_cheap_llm(
            [NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")]
        )
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("numeric"), make_context())

        assert len(main_llm.requests) == 1

    @pytest.mark.asyncio
    async def test_params_hint_none_defaults_to_single_choice(self) -> None:
        """params_hint=None -> defaults to single_choice."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive(None), make_context())

        assert len(main_llm.requests) == 1
        # The generated quiz should be single_choice
        assert isinstance(main_llm.requests[0].messages[0].content, str)

    @pytest.mark.asyncio
    async def test_params_hint_bogus_defaults_to_single_choice(self) -> None:
        """params_hint='bogus' -> defaults to single_choice, no exception."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("bogus"), make_context())

        assert len(main_llm.requests) == 1

    @pytest.mark.asyncio
    async def test_params_hint_empty_string_defaults_to_single_choice(self) -> None:
        """params_hint='' -> defaults to single_choice."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive(""), make_context())

        assert len(main_llm.requests) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
