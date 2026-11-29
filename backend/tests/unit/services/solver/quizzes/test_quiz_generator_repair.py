"""Tests for QuizGenerator - repair request structure, decision log, errors, and result."""

import logging
from asyncio import CancelledError
from collections.abc import Sequence
from uuid import uuid4

import pytest

from src.app.contracts.llm.token_usage import TokenUsage
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective, ReaderProfile
from src.app.exceptions.llm import LLMOutputTruncatedError, LLMSchemaError, LLMTimeoutError
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.quizzes.prompts import PROMPT_VERSION
from src.app.services.solver.quizzes.quiz_generator import QuizGenerationResult, QuizGenerator
from src.app.services.solver.quizzes.quiz_verifier import QuizVerifier, SolverAnswer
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

pytestmark = pytest.mark.unit


# ==============================================================================
# TEST FIXTURES (shared with test_quiz_generator.py)
# ==============================================================================


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


def build_single_choice_quiz() -> SingleChoiceQuiz:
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


def make_fake_cheap_llm(answers: Sequence[SolverAnswer | BaseException]) -> FakeLLMClient:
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
# QUIZ GENERATOR TESTS - REPAIR REQUEST STRUCTURE
# ==============================================================================


class TestQuizGeneratorRepairRequest:
    @pytest.mark.asyncio
    async def test_repair_request_contains_original_user_message(self) -> None:
        """Repair request preserves original user message as first message."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"])
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["b"])

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context())

        repair_request = main_llm.requests[1]
        assert repair_request.messages[0].role == "user"
        # Original user message should be identical to first request's user message
        gen_request = main_llm.requests[0]
        assert repair_request.messages[0].content == gen_request.messages[0].content

    @pytest.mark.asyncio
    async def test_repair_request_contains_assistant_quiz_json(self) -> None:
        """Second message in repair is assistant with the first quiz JSON."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"])
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["b"])

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context())

        repair_request = main_llm.requests[1]
        assert repair_request.messages[1].role == "assistant"
        assert repair_request.messages[1].content == first_quiz.model_dump_json()

    @pytest.mark.asyncio
    async def test_repair_request_contains_feedback_and_solver_answer(self) -> None:
        """Third message in repair contains <feedback> and <solver_answer>."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"], reasoning="The source says London.")
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["b"])

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context())

        repair_request = main_llm.requests[1]
        feedback_msg = repair_request.messages[2]
        assert feedback_msg.role == "user"
        content = feedback_msg.content
        assert "<feedback>" in content
        assert "mismatch" in content
        assert "<solver_answer>" in content
        assert "choice_ids" in content
        assert "reasoning" in content
        assert "The source says London." in content

    @pytest.mark.asyncio
    async def test_repair_request_preserves_purpose_and_type(self) -> None:
        """Repair request keeps purpose='quiz_gen' and same quiz type."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"])
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["b"])

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context())

        gen_request = main_llm.requests[0]
        repair_request = main_llm.requests[1]
        assert repair_request.purpose == "quiz_gen"
        assert repair_request.purpose == gen_request.purpose
        assert repair_request.system == gen_request.system
        assert repair_request.max_tokens == gen_request.max_tokens
        assert repair_request.temperature == gen_request.temperature
        assert repair_request.metadata == gen_request.metadata

    @pytest.mark.asyncio
    async def test_repair_request_no_private_keys_in_feedback(self) -> None:
        """Repair feedback must not contain correct_id, answer, steps, etc."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"])
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["b"])

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context())

        repair_request = main_llm.requests[1]
        content = repair_request.messages[2].content
        # Quiz private fields that must not leak into repair feedback.
        # solver_answer fields (choice_ids, order, value, ambiguous, reasoning) are intentionally included.
        # NumericQuiz has 'answer' as a field but this test uses single_choice.
        quiz_private_fields = [
            "correct_id",
            "correct_ids",
            "correct_order",
            "explanation",
            "why_wrong",
            "common_mistakes",
            "given",
            "steps",
            "tolerance",
        ]

        for field in quiz_private_fields:
            # The key itself should not appear in the feedback message
            # (solver_answer is intentionally included and has its own fields like 'value')
            assert field not in content, f"Private field '{field}' leaked into repair feedback"


# ==============================================================================
# QUIZ GENERATOR TESTS - DECISION LOG
# ==============================================================================


class TestQuizGeneratorDecisionLog:
    @pytest.mark.asyncio
    async def test_one_decision_log_entry_per_generate(self) -> None:
        """Exactly one quiz_check call per generate() call."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        await generator.generate(make_directive("single_choice"), make_context("key-1"))

        counters = metrics.counters_named("quiz.generated")
        assert len(counters) == 1

    @pytest.mark.asyncio
    async def test_decision_log_contains_quiz_metadata(self, caplog: pytest.LogCaptureFixture) -> None:
        """Decision log entry has all required fields."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        context = make_context("test-key-456")
        with caplog.at_level(logging.INFO, logger="grasp.decisions"):
            await generator.generate(make_directive("single_choice"), context)

        (event,) = caplog.records
        expected = {
            "event": "quiz.check",
            "quiz_key": context.quiz_key,
            "document_id": str(context.document_id),
            "part_id": str(context.part_id),
            "prompt_version": PROMPT_VERSION,
            "type": "single_choice",
            "outcome": "kept",
            "reason": "matched",
        }
        assert {name: vars(event)[name] for name in expected} == expected


# ==============================================================================
# QUIZ GENERATOR TESTS - ERROR PROPAGATION
# ==============================================================================


class TestQuizGeneratorErrorPropagation:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("main_before_failure", "solver_before_failure", "failed_model"),
        [(0, 0, "main"), (1, 0, "solver"), (1, 1, "main"), (2, 1, "solver")],
        ids=["generate", "verify", "repair", "verify-repair"],
    )
    @pytest.mark.parametrize(
        ("errors", "reason"),
        [
            (
                [LLMSchemaError("Malformed response", raw_output="{"), LLMSchemaError("Empty response", raw_output="")],
                "invalid_model_response",
            ),
            ([LLMOutputTruncatedError("Response exceeded the token limit")], "truncated_model_response"),
        ],
        ids=["exhausted-schema-retry", "truncated-output"],
    )
    async def test_unusable_model_response_drops_quiz(
        self,
        main_before_failure: int,
        solver_before_failure: int,
        failed_model: str,
        errors: Sequence[BaseException],
        reason: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        main_script: list[Quiz | BaseException] = [build_single_choice_quiz()] * main_before_failure
        solver_script: list[SolverAnswer | BaseException] = [
            make_solver_answer(choice_ids=["a"])
        ] * solver_before_failure
        failed_script = main_script if failed_model == "main" else solver_script
        failed_script.extend(errors)
        main_llm = make_fake_main_llm(main_script)
        cheap_llm = make_fake_cheap_llm(solver_script)
        metrics = make_recording_metrics()
        generator = QuizGenerator(
            llm=main_llm, verifier=QuizVerifier(llm=cheap_llm), decision_log=DecisionLog(metrics=metrics)
        )

        with caplog.at_level(logging.INFO, logger="grasp.decisions"):
            result = await generator.generate(make_directive(), make_context())

        assert result == QuizGenerationResult(quiz=None, outcome="dropped", reason=reason)
        assert len(main_llm.requests) == len(main_script)
        assert len(cheap_llm.requests) == len(solver_script)
        (event,) = caplog.records
        assert event.__dict__["reason"] == result.reason
        (counter,) = metrics.counters_named("quiz.generated")
        assert counter.labels == {"type": "single_choice", "outcome": "dropped"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [LLMTimeoutError(), CancelledError()])
    async def test_provider_failure_and_cancellation_propagate(self, error: BaseException) -> None:
        main_llm = make_fake_main_llm([error])
        cheap_llm = make_fake_cheap_llm([])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        with pytest.raises(type(error)):
            await generator.generate(make_directive("single_choice"), make_context())

        counters = metrics.counters_named("quiz.generated")
        assert len(counters) == 0


# ==============================================================================
# QUIZ GENERATION RESULT TESTS
# ==============================================================================


class TestQuizGenerationResult:
    def test_immutable_dataclass(self) -> None:
        """QuizGenerationResult is frozen and uses slots."""
        result = QuizGenerationResult(quiz=None, outcome="dropped", reason="mismatch")
        with pytest.raises(AttributeError):
            result.outcome = "kept"  # type: ignore[misc]

    def test_slots_no_dict(self) -> None:
        """Instances have no __dict__ due to slots."""
        result = QuizGenerationResult(quiz=None, outcome="dropped", reason="mismatch")
        assert not hasattr(result, "__dict__")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
