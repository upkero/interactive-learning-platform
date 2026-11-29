"""Tests for QuizVerifier - independent quiz verification without answer key."""

from collections.abc import Sequence

import pytest

from src.app.contracts.llm.token_usage import TokenUsage
from src.app.services.solver.quizzes.prompts import VERIFY_SYSTEM_PROMPT
from src.app.services.solver.quizzes.quiz_verifier import QuizCheck, QuizVerifier, SolverAnswer
from src.app.services.solver.quizzes.schemas import (
    Given,
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    Quiz,
    SingleChoiceQuiz,
    Step,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient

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


def build_numeric_quiz_unsafe_expr() -> NumericQuiz:
    """Quiz with unsafe expression (division by zero)."""
    return NumericQuiz(
        prompt="Calculate 1/0.",
        explanation="Division by zero is undefined.",
        given=[],
        steps=[Step(name="result", expr="1 / 0", comment="Unsafe")],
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
    answers: Sequence[SolverAnswer | BaseException],
) -> FakeLLMClient:
    """Create a FakeLLMClient with scripted structured answers."""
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
        ans = make_solver_answer(value=28.27)
        assert ans.value == 28.27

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
        fake = make_fake_llm([make_solver_answer(order=["a", "b", "c", "d"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_mismatch_different_order(self) -> None:
        """Solver returns different permutation -> mismatch."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([make_solver_answer(order=["a", "c", "b", "d"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_partial_order_rejected(self) -> None:
        """Solver returns incomplete order -> mismatch."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([make_solver_answer(order=["a", "b"])])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_ambiguous_returns_false(self) -> None:
        quiz = build_ordering_quiz()
        fake = make_fake_llm([make_solver_answer(order=["a", "b", "c", "d"], ambiguous=True)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "ambiguous"


# ==============================================================================
# NUMERIC TESTS
# ==============================================================================


class TestNumericVerification:
    @pytest.mark.asyncio
    async def test_match_within_tolerance(self) -> None:
        """Solver returns value within tolerance -> matched."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm([make_solver_answer(value=28.27)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_match_near_zero_uses_abs_tol(self) -> None:
        """For answer near zero, absolute tolerance 1e-9 applies."""
        quiz = build_numeric_quiz_near_zero()
        fake = make_fake_llm([make_solver_answer(value=5e-10)])  # Within 1e-9
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is True
        assert result.reason == "matched"

    @pytest.mark.asyncio
    async def test_mismatch_outside_tolerance(self) -> None:
        """Solver returns value outside tolerance -> mismatch."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm([make_solver_answer(value=10.0)])  # Far from 28.27
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_none_value_rejected(self) -> None:
        """Solver returns None for numeric -> mismatch."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm([make_solver_answer(value=None)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "mismatch"

    @pytest.mark.asyncio
    async def test_ambiguous_returns_false(self) -> None:
        quiz = build_numeric_quiz()
        fake = make_fake_llm([make_solver_answer(value=28.27, ambiguous=True)])
        verifier = QuizVerifier(llm=fake)

        result = await verifier.check(quiz, source_fragment="source", quiz_key="key1")

        assert result.ok is False
        assert result.reason == "ambiguous"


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
            steps=[Step(name="result", expr="b + 1", comment="b unknown")],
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


# ==============================================================================
# VERIFIER REQUEST CONTENT TESTS
# ==============================================================================


class TestVerifierRequestContent:
    @pytest.mark.asyncio
    async def test_request_purpose_is_quiz_verify(self) -> None:
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        assert len(fake.requests) == 1
        assert fake.requests[0].purpose == "quiz_verify"

    @pytest.mark.asyncio
    async def test_request_system_prompt_is_verify_prompt(self) -> None:
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        request = fake.requests[0]
        assert len(request.system) == 1
        assert request.system[0].text == VERIFY_SYSTEM_PROMPT
        assert request.system[0].cache is True

    @pytest.mark.asyncio
    async def test_request_temperature_zero(self) -> None:
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        assert fake.requests[0].temperature == 0.0

    @pytest.mark.asyncio
    async def test_request_max_tokens_1024(self) -> None:
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        assert fake.requests[0].max_tokens == 1024

    @pytest.mark.asyncio
    async def test_request_metadata_contains_only_quiz_key(self) -> None:
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="secret-key-123")

        assert fake.requests[0].metadata == {"quiz_key": "secret-key-123"}

    @pytest.mark.asyncio
    async def test_request_no_key_fields_in_payload(self) -> None:
        """Verifier request must not contain correct_id, answer, steps, etc."""
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        content = fake.requests[0].messages[0].content
        forbidden = [
            "correct_id",
            "correct_ids",
            "correct_order",
            "answer",
            "explanation",
            "why_wrong",
            "common_mistakes",
            "given",
            "steps",
            "tolerance",
        ]
        for field in forbidden:
            # The key itself should not appear in the payload
            # (it might appear in the source fragment, that's OK)
            assert field not in content or field in "source_fragment"

    @pytest.mark.asyncio
    async def test_numeric_request_no_given_steps(self) -> None:
        """Numeric verifier request must not include given/steps."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm([make_solver_answer(value=28.27)])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        content = fake.requests[0].messages[0].content
        # Should only have type, prompt, unit
        assert "given" not in content
        assert "steps" not in content
        assert "answer" not in content
        assert "tolerance" not in content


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
        fake = make_fake_llm([make_solver_answer(order=[])])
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
            steps=[Step(name="x", expr="1 / 3", comment="")],
            answer=0.3333333333333333,
            tolerance=1e-6,
            common_mistakes=["x = 0.3"],
        )
        fake = make_fake_llm([make_solver_answer(value=0.333333)])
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


# ==============================================================================
# SCHEMA COMPLIANCE
# ==============================================================================


class TestSchemaCompliance:
    @pytest.mark.asyncio
    async def test_all_quiz_types_call_llm_with_correct_schema(self) -> None:
        """Verify each quiz type results in a proper structured call."""
        quizzes: list[Quiz] = [
            build_single_choice_quiz(),
            build_multiple_choice_quiz(),
            build_ordering_quiz(),
            build_numeric_quiz(),
        ]

        for quiz in quizzes:
            fake = make_fake_llm([make_solver_answer(choice_ids=["a"], order=["a"], value=1.0)])
            verifier = QuizVerifier(llm=fake)

            if isinstance(quiz, NumericQuiz):
                # For numeric, we need to set value
                fake._structured = [make_solver_answer(value=28.27)]

            await verifier.check(quiz, source_fragment="source", quiz_key="key1")

            assert len(fake.requests) == 1
            # The schema validation happens inside call_structured via FakeLLMClient


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
