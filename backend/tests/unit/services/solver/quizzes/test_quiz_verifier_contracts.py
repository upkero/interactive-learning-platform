"""Tests for QuizVerifier request contracts and payload verification."""

import json
from collections.abc import Sequence

import pytest

from src.app.services.solver.quizzes.prompts import VERIFY_SYSTEM_PROMPT, render_for_solver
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
    Quiz,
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
    async def test_single_choice_request_no_key_fields_in_payload(self) -> None:
        """Verifier request for single_choice must not contain key fields."""
        quiz = build_single_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["b"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        content: str = fake.requests[0].messages[0].content  # type: ignore[assignment]
        # Split into source tag and JSON payload
        _, payload_json = content.split("\n", 1)
        payload = json.loads(payload_json)

        # Only public fields should be present
        assert payload["type"] == "single_choice"
        assert "prompt" in payload
        assert "options" in payload
        assert len(payload["options"]) == 3

        forbidden = [
            "correct_id",
            "explanation",
            "why_wrong",
        ]
        for field in forbidden:
            assert field not in payload
        for opt in payload["options"]:
            assert "why_wrong" not in opt

    @pytest.mark.asyncio
    async def test_multiple_choice_request_no_key_fields_in_payload(self) -> None:
        """Verifier request for multiple_choice must not contain key fields."""
        quiz = build_multiple_choice_quiz()
        fake = make_fake_llm([make_solver_answer(choice_ids=["a", "b", "d"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        content: str = fake.requests[0].messages[0].content  # type: ignore[assignment]
        _, payload_json = content.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "multiple_choice"
        assert "prompt" in payload
        assert "options" in payload
        assert len(payload["options"]) == 4

        forbidden = ["correct_ids", "explanation", "why_wrong"]
        for field in forbidden:
            assert field not in payload
        for opt in payload["options"]:
            assert "why_wrong" not in opt

    @pytest.mark.asyncio
    async def test_ordering_request_no_key_fields_in_payload(self) -> None:
        """Verifier request for ordering must not contain key fields."""
        quiz = build_ordering_quiz()
        fake = make_fake_llm([ordering_answer(["a", "b", "c", "d"])])
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        content: str = fake.requests[0].messages[0].content  # type: ignore[assignment]
        _, payload_json = content.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "ordering"
        assert "prompt" in payload
        assert "items" in payload
        assert len(payload["items"]) == 4

        forbidden = ["correct_order", "explanation", "common_mistakes", "why_wrong"]
        for field in forbidden:
            assert field not in payload
        for item in payload["items"]:
            assert "why_wrong" not in item

    @pytest.mark.asyncio
    async def test_numeric_request_no_key_fields_in_payload(self) -> None:
        """Verifier request for numeric must not contain key fields."""
        quiz = build_numeric_quiz()
        fake = make_fake_llm(
            [NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")]
        )
        verifier = QuizVerifier(llm=fake)

        await verifier.check(quiz, source_fragment="src", quiz_key="key1")

        content: str = fake.requests[0].messages[0].content  # type: ignore[assignment]
        _, payload_json = content.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "numeric"
        assert "prompt" in payload
        assert "unit" in payload
        assert payload["unit"] == "cm²"

        forbidden = ["answer", "tolerance", "given", "steps", "explanation", "common_mistakes"]
        for field in forbidden:
            assert field not in payload

    @pytest.mark.asyncio
    async def test_all_types_request_uses_render_for_solver(self) -> None:
        """Verify that request content matches render_for_solver output exactly."""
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
                fake._structured = [
                    NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")
                ]
            elif isinstance(quiz, OrderingQuiz):
                fake._structured = [ordering_answer(["a", "b", "c", "d"])]

            await verifier.check(quiz, source_fragment="src", quiz_key="key1")

            content = fake.requests[0].messages[0].content
            expected = render_for_solver(quiz, "src", "key1")
            assert content == expected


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
                fake._structured = [
                    NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")
                ]
            elif isinstance(quiz, OrderingQuiz):
                fake._structured = [ordering_answer(["a", "b", "c", "d"])]

            await verifier.check(quiz, source_fragment="source", quiz_key="key1")

            assert len(fake.requests) == 1
            # The schema validation happens inside call_structured via FakeLLMClient


# ==============================================================================
# RENDER_FOR_SOLVER CONTRACT TESTS
# ==============================================================================


class TestRenderForSolverContract:
    """Tests that verify the public payload contract used by verifier."""

    def test_single_choice_payload_structure(self) -> None:
        quiz = build_single_choice_quiz()
        result = render_for_solver(quiz, "source", "key1")
        _, payload_json = result.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "single_choice"
        assert "prompt" in payload
        assert "options" in payload
        assert len(payload["options"]) == 3
        for opt in payload["options"]:
            assert set(opt.keys()) == {"id", "text"}

    def test_multiple_choice_payload_structure(self) -> None:
        quiz = build_multiple_choice_quiz()
        result = render_for_solver(quiz, "source", "key1")
        _, payload_json = result.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "multiple_choice"
        assert "prompt" in payload
        assert "options" in payload
        assert len(payload["options"]) == 4
        for opt in payload["options"]:
            assert set(opt.keys()) == {"id", "text"}

    def test_ordering_payload_structure(self) -> None:
        quiz = build_ordering_quiz()
        result = render_for_solver(quiz, "source", "key1")
        _, payload_json = result.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "ordering"
        assert "prompt" in payload
        assert "items" in payload
        assert len(payload["items"]) == 4
        for item in payload["items"]:
            assert set(item.keys()) == {"id", "text"}

    def test_numeric_payload_structure(self) -> None:
        quiz = build_numeric_quiz()
        result = render_for_solver(quiz, "source", "key1")
        _, payload_json = result.split("\n", 1)
        payload = json.loads(payload_json)

        assert payload["type"] == "numeric"
        assert "prompt" in payload
        assert "unit" in payload
        assert set(payload.keys()) == {"type", "prompt", "unit"}
