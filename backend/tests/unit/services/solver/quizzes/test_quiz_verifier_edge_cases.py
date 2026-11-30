"""Tests for QuizVerifier edge cases and validation."""

from collections.abc import Sequence

import pytest

from src.app.services.solver.quizzes.quiz_verifier import (
    NumericSolverAnswer,
    OrderingSolverAnswer,
    QuizCheck,
    QuizVerifier,
    SolverAnswer,
)
from src.app.services.solver.quizzes.schemas import (
    Given,
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    SingleChoiceQuiz,
    Step,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fixtures.quiz_solver import ordering_answer

pytestmark = pytest.mark.unit


# ==============================================================================
# TEST FIXTURES
# ==============================================================================


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


def build_single_choice_quiz() -> SingleChoiceQuiz:
    return SingleChoiceQuiz(
        prompt="What is the capital of France?",
        explanation="Paris is the capital city of France.",
        options=[
            make_option(
                "a",
                "London",
                "London is the capital of the UK, not France",
            ),
            make_option("b", "Paris"),
            make_option(
                "c",
                "Berlin",
                "Berlin is the capital of Germany, not France",
            ),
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
        explanation="Observation → Hypothesis → Experiment → Conclusion",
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
    return NumericQuiz(
        prompt="Calculate the area of a circle with radius 3 cm.",
        explanation="Area = pi * r^2",
        given=[Given(name="r", value=3.0)],
        steps=[Step(name="area", expr="pi * r ** 2", comment="Area formula")],
        answer=28.274333882308138,
        unit="cm²",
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


def make_fake_llm(
    answers: Sequence[NumericSolverAnswer | OrderingSolverAnswer | SolverAnswer | BaseException],
) -> FakeLLMClient:
    """Create a FakeLLMClient with scripted structured answers."""
    from src.app.contracts.llm.token_usage import TokenUsage

    return FakeLLMClient(
        structured=list(answers),
        usage=TokenUsage(input_tokens=10, output_tokens=20),
    )


# ==============================================================================
# SOLVERANSWER VALIDATION TESTS
# ==============================================================================


class TestSolverAnswerValidation:
    def test_valid_single_choice_answer(self) -> None:
        ans = make_solver_answer(choice_ids=["b"])
        assert ans.choice_ids == ["b"]
        assert ans.ambiguous is False

    def test_valid_multiple_choice_answer(self) -> None:
        ans = make_solver_answer(choice_ids=["a", "d"])
        assert ans.choice_ids == ["a", "d"]

    def test_valid_ordering_answer(self) -> None:
        ans = make_solver_answer(order=["a", "b", "c", "d"])
        assert ans.order == ["a", "b", "c", "d"]

    def test_valid_numeric_answer(self) -> None:
        ans = NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")
        assert ans.numeric_answer == 28.27

    def test_ambiguous_flag_required(self) -> None:
        ans = make_solver_answer(ambiguous=True)
        assert ans.ambiguous is True

    def test_reasoning_max_length(self) -> None:
        long_reasoning = "x" * 800
        ans = make_solver_answer(reasoning=long_reasoning)
        assert len(ans.reasoning) == 800

    def test_reasoning_too_long_rejected(self) -> None:
        with pytest.raises(ValueError):
            make_solver_answer(reasoning="x" * 801)

    def test_extra_fields_forbidden(self) -> None:
        with pytest.raises(ValueError):
            # Use type: ignore to bypass mypy for testing extra field rejection
            SolverAnswer(  # type: ignore[call-arg]
                choice_ids=["a"],
                ambiguous=False,
                reasoning="test",
                extra_field="not allowed",
            )

    def test_value_must_be_finite(self) -> None:
        with pytest.raises(ValueError):
            make_solver_answer(value=float("inf"))

        with pytest.raises(ValueError):
            make_solver_answer(value=float("nan"))

    def test_default_empty_lists(self) -> None:
        ans = SolverAnswer(ambiguous=False, reasoning="test")
        assert ans.choice_ids == []
        assert ans.order == []


# ==============================================================================
# QUIZCHECK TESTS
# ==============================================================================


class TestQuizCheck:
    def test_immutable_dataclass(self) -> None:
        check = QuizCheck(ok=True, reason="matched")
        with pytest.raises(AttributeError):
            check.ok = False  # type: ignore[misc]

    def test_solver_optional(self) -> None:
        check = QuizCheck(ok=False, reason="recompute_failed: division by zero")
        assert check.solver is None

    def test_solver_present_when_matched(self) -> None:
        ans = make_solver_answer(choice_ids=["b"])
        check = QuizCheck(ok=True, reason="matched", solver=ans)
        assert check.solver is not None
        assert check.solver.choice_ids == ["b"]


# ==============================================================================
# EDGE CASES
# ==============================================================================


class TestEdgeCases:
    @pytest.mark.asyncio
    async def test_multiple_choice_empty_solver_answer(self) -> None:
        """Empty choice_ids -> mismatch."""
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=[])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_ordering_empty_solver_answer(self) -> None:
        """Empty order -> mismatch."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([ordering_answer([])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_single_choice_empty_solver_answer(self) -> None:
        """Empty choice_ids -> mismatch."""
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=[])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_numeric_very_small_tolerance(self) -> None:
        """Test with very small tolerance."""
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[],
            steps=[Step(name="x", expr="1 / 3", comment="One third")],
            answer=0.3333333333333333,
            tolerance=1e-6,
            common_mistakes=["x = 0.3"],
        )
        fake = make_fake_llm(
            [NumericSolverAnswer(numeric_answer=0.333333, ambiguous=False, reasoning="Calculated from the source.")]
        )
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True

    @pytest.mark.asyncio
    async def test_reasoning_preserved_in_result(self) -> None:
        """Solver's reasoning should be preserved in QuizCheck."""
        quiz = build_single_choice_quiz()
        reasoning = "The source states Paris is the capital of France."
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"], reasoning=reasoning)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.solver is not None
        assert result.solver.reasoning == reasoning
