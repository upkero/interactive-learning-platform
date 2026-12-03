"""Tests for QuizVerifier matching logic (all 4 quiz types)."""

from collections.abc import Sequence

import pytest

from src.app.services.solver.quizzes.quiz_verifier import (
    NumericSolverAnswer,
    OrderingSolverAnswer,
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


def build_numeric_quiz_near_zero() -> NumericQuiz:
    """Quiz with answer near zero to test abs_tol."""
    return NumericQuiz(
        prompt="What is sin(0)?",
        explanation="sin(0) = 0",
        given=[],
        steps=[Step(name="result", expr="sin(0)", comment="Sine of zero")],
        answer=0.0,
        unit="",
        tolerance=0.01,
        common_mistakes=["result = 1"],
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
# SINGLE CHOICE TESTS
# ==============================================================================


class TestSingleChoiceVerification:
    @pytest.mark.asyncio
    async def test_match_returns_ok(self) -> None:
        """Solver returns correct answer -> matched."""
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"
        assert result.solver is not None
        assert result.solver.choice_ids == ["b"]

    @pytest.mark.asyncio
    async def test_mismatch_returns_not_ok(self) -> None:
        """Solver returns wrong answer -> mismatch."""
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["a"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"
        assert result.solver is not None
        assert result.solver.choice_ids == ["a"]

    @pytest.mark.asyncio
    async def test_ambiguous_returns_false(self) -> None:
        """Solver marks ambiguous -> ok=False, reason=ambiguous."""
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"], ambiguous=True)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "ambiguous"
        assert result.solver is not None
        assert result.solver.ambiguous is True


# ==============================================================================
# MULTIPLE CHOICE TESTS
# ==============================================================================


class TestMultipleChoiceVerification:
    @pytest.mark.asyncio
    async def test_match_exact_set(self) -> None:
        """Solver returns exactly the correct IDs (order doesn't matter)."""
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["d", "a", "b"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_mismatch_different_set(self) -> None:
        """Solver returns different set of IDs -> mismatch."""
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["a", "c"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_duplicate_ids_rejected(self) -> None:
        """Solver returns duplicate IDs -> mismatch (not a valid set)."""
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["a", "a", "b"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_wrong_count_rejected(self) -> None:
        """Solver returns wrong number of IDs -> mismatch."""
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["a"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_ambiguous_returns_false(self) -> None:
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["a", "b", "d"], ambiguous=True)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "ambiguous"


# ==============================================================================
# ORDERING TESTS
# ==============================================================================


class TestOrderingVerification:
    @pytest.mark.asyncio
    async def test_match_exact_sequence(self) -> None:
        """Solver returns exact correct order -> matched."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([ordering_answer(["a", "b", "c", "d"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_mismatch_different_order(self) -> None:
        """Solver returns different permutation -> mismatch."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([ordering_answer(["a", "c", "b", "d"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_partial_order_rejected(self) -> None:
        """Solver returns incomplete order -> mismatch."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([ordering_answer(["a", "b"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_ambiguous_returns_false(self) -> None:
        quiz = build_ordering_quiz()
        fake = make_fake_llm([ordering_answer(["a", "b", "c", "d"], ambiguous=True)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "ambiguous"


# ==============================================================================
# NUMERIC VERIFICATION TESTS (solver matching, not recompute)
# ==============================================================================


@pytest.mark.parametrize("ambiguous", [True, False])
async def test_convection_ordering_cannot_pass_without_strict_adjacency(ambiguous: bool) -> None:
    quiz = OrderingQuiz(
        prompt="Arrange the stages of heating water until convection starts.",
        explanation="The warmer and cooler water move in opposite directions.",
        items=[
            Option(id="a", text="The stove heats the bottom of the pot."),
            Option(id="b", text="Warmer water rises."),
            Option(id="c", text="Cooler water sinks."),
        ],
        correct_order=["a", "b", "c"],
        common_mistakes=["The two currents can overlap."],
    )
    solver_answer = OrderingSolverAnswer(
        order=[] if ambiguous else ["a", "b", "c"],
        adjacent_reasons=[] if ambiguous else ["The heating starts before the water moves."],
        ambiguous=ambiguous,
        reasoning="Warmer water rising and cooler water sinking can happen simultaneously.",
    )
    fake = make_fake_llm([solver_answer])

    result = await QuizVerifier(llm=fake).check(
        quiz,
        source_fragment="Heating from below causes warm water to rise while cooler water sinks.",
        quiz_key="ordering-key",
    )

    assert result.ok is False
    assert result.reason == ("ambiguous" if ambiguous else "order_not_proven")
    assert result.solver is not None and result.solver.reasoning == solver_answer.reasoning
    assert len(fake.requests) == 1


class TestNumericVerification:
    @pytest.mark.asyncio
    async def test_match_within_tolerance(self) -> None:
        """Solver returns value within tolerance -> matched."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm(
            [NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")]
        )
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_match_near_zero_uses_abs_tol(self) -> None:
        """For answer near zero, absolute tolerance 1e-9 applies."""
        quiz = build_numeric_quiz_near_zero()
        fake = make_fake_llm(
            [NumericSolverAnswer(numeric_answer=5e-10, ambiguous=False, reasoning="Calculated from the source.")]
        )  # Within 1e-9
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_mismatch_outside_tolerance(self) -> None:
        """Solver returns value outside tolerance -> mismatch."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm(
            [NumericSolverAnswer(numeric_answer=10.0, ambiguous=False, reasoning="Calculated from the source.")]
        )  # Far from 28.27
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_ambiguous_returns_false(self) -> None:
        quiz = build_numeric_quiz()
        fake = make_fake_llm(
            [NumericSolverAnswer(numeric_answer=None, ambiguous=True, reasoning="Insufficient information.")]
        )
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "ambiguous"
