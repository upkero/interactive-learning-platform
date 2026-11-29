"""Tests for QuizVerifier numeric recompute logic."""

import pytest

from src.app.services.solver.quizzes.quiz_verifier import QuizVerifier, SolverAnswer
from src.app.services.solver.quizzes.schemas import (
    Given,
    NumericQuiz,
    Step,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient

pytestmark = pytest.mark.unit


# ==============================================================================
# TEST FIXTURES
# ==============================================================================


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
    answers: list[SolverAnswer | BaseException],
) -> FakeLLMClient:
    """Create a FakeLLMClient with scripted structured answers."""
    from src.app.contracts.llm.token_usage import TokenUsage

    return FakeLLMClient(
        structured=list(answers),
        usage=TokenUsage(input_tokens=10, output_tokens=20),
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


def build_numeric_quiz_unsafe_expr() -> NumericQuiz:
    """Quiz with unsafe expression (division by zero)."""
    return NumericQuiz(
        prompt="Calculate 1/0.",
        explanation="Division by zero is undefined.",
        given=[],
        steps=[Step(name="result", expr="1 / 0", comment="Unsafe expression")],
        answer=0.0,
        unit="",
        tolerance=0.01,
        common_mistakes=["Division by zero is not allowed"],
    )


def build_numeric_quiz_mismatch() -> NumericQuiz:
    """Quiz where recompute gives different answer than stored."""
    return NumericQuiz(
        prompt="Calculate 2 + 2.",
        explanation="2 + 2 = 4",
        given=[],
        steps=[Step(name="result", expr="2 + 2", comment="Addition")],
        answer=5.0,  # Wrong answer stored
        unit="",
        tolerance=0.01,
        common_mistakes=["result = 3"],
    )


# ==============================================================================
# RECOMPUTE TESTS (NUMERIC ONLY)
# ==============================================================================


class TestNumericRecompute:
    @pytest.mark.asyncio
    async def test_recompute_mismatch_no_llm_call(self) -> None:
        """Recompute mismatch -> returns immediately, LLM not called."""
        quiz = build_numeric_quiz_mismatch()  # Steps give 4.0, answer is 5.0
        fake = make_fake_llm([])  # No answers queued - should not be called
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason.startswith("recompute_mismatch:")
        assert "steps give 4" in result.reason
        assert "answer 5" in result.reason
        assert result.solver is None
        # Verify LLM was not called
        assert len(fake.requests) == 0

    @pytest.mark.asyncio
    async def test_recompute_unsafe_no_llm_call(self) -> None:
        """Unsafe expression -> returns immediately, LLM not called."""
        quiz = build_numeric_quiz_unsafe_expr()  # Division by zero
        fake = make_fake_llm([])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason.startswith("recompute_failed:")
        assert "Division by zero" in result.reason
        assert result.solver is None
        assert len(fake.requests) == 0

    @pytest.mark.asyncio
    async def test_recompute_success_calls_llm(self) -> None:
        """Recompute matches -> LLM is called for verification."""
        quiz = build_numeric_quiz()  # Steps give correct answer
        fake = make_fake_llm([make_solver_answer(value=28.27)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert len(fake.requests) == 1
        assert fake.requests[0].purpose == "quiz_verify"

    @pytest.mark.asyncio
    async def test_recompute_value_error_no_llm_call(self) -> None:
        """ValueError during recompute -> no LLM call."""
        # Quiz with unknown variable in step
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[Given(name="a", value=1.0)],
            steps=[Step(name="result", expr="b + 1", comment="Unknown variable")],
            answer=1.0,
            tolerance=0.01,
            common_mistakes=["x"],
        )
        fake = make_fake_llm([])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason.startswith("recompute_failed:")
        assert result.solver is None
        assert len(fake.requests) == 0

    @pytest.mark.asyncio
    async def test_recompute_arithmetic_error_no_llm_call(self) -> None:
        """ArithmeticError (e.g., overflow) -> no LLM call."""
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[],
            steps=[Step(name="result", expr="1e300 * 1e300", comment="Overflow")],
            answer=1.0,
            tolerance=0.01,
            common_mistakes=["x"],
        )
        fake = make_fake_llm([])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason.startswith("recompute_failed:")
        assert result.solver is None
        assert len(fake.requests) == 0

    @pytest.mark.asyncio
    async def test_recompute_unexpected_exception_no_llm_call(self) -> None:
        """Unexpected exception during recompute -> no LLM call."""
        # Create a quiz that causes an AttributeError during recompute
        # by using a step with an invalid name (will be caught by schema)
        # We test that any exception bubbles up as recompute_failed
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[],
            steps=[Step(name="result", expr="invalid_syntax(", comment="Syntax error")],
            answer=1.0,
            tolerance=0.01,
            common_mistakes=["x"],
        )
        fake = make_fake_llm([])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason.startswith("recompute_failed:")
        assert result.solver is None
        assert len(fake.requests) == 0


# ==============================================================================
# NUMERIC IS CLOSE TESTS
# ==============================================================================


class TestNumericIsClose:
    @pytest.mark.asyncio
    async def test_isclose_rel_tol(self) -> None:
        """Test relative tolerance comparison."""
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[],
            steps=[Step(name="x", expr="100.0", comment="Hundred")],
            answer=100.0,
            tolerance=0.01,  # 1% relative tolerance
            common_mistakes=["x = 90"],
        )
        # 101 is within 1% of 100
        fake = make_fake_llm([make_solver_answer(value=101.0)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")
        assert result.ok is True

    @pytest.mark.asyncio
    async def test_isclose_abs_tol_for_zero(self) -> None:
        """Test absolute tolerance 1e-9 for near-zero answers."""
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[],
            steps=[Step(name="x", expr="0.0", comment="Zero")],
            answer=0.0,
            tolerance=0.01,
            common_mistakes=["x = 0.1"],
        )
        # 5e-10 is within abs_tol=1e-9
        fake = make_fake_llm([make_solver_answer(value=5e-10)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")
        assert result.ok is True

        # 2e-9 is outside abs_tol=1e-9
        fake2 = make_fake_llm([make_solver_answer(value=2e-9)])
        verifier2 = QuizVerifier(llm=fake2)

        result2 = await verifier2.check(quiz, source_fragment="source", quiz_key="key1")
        assert result2.ok is False

    @pytest.mark.asyncio
    async def test_isclose_both_tolerances(self) -> None:
        """Test that both rel_tol and abs_tol are used (math.isclose behavior)."""
        quiz = NumericQuiz(
            prompt="Test",
            explanation="Test",
            given=[],
            steps=[Step(name="x", expr="1e-10", comment="Very small")],
            answer=1e-10,
            tolerance=0.01,
            common_mistakes=["x = 1e-8"],
        )
        # 1.5e-10 is close to 1e-10
        fake = make_fake_llm([make_solver_answer(value=1.5e-10)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")
        # 1.5e-10 vs 1e-10: rel diff = 0.5 > 0.01, but abs diff = 0.5e-10 < 1e-9
        # So it should pass due to abs_tol
        assert result.ok is True
