"""Tests for QuizGenerator - core generation loop outcomes (kept, rewritten, dropped)."""

import json
from collections.abc import Sequence
from dataclasses import replace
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
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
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
# QUIZ GENERATOR TESTS - KEPT
# ==============================================================================


class TestQuizGeneratorKept:
    @pytest.mark.asyncio
    async def test_kept_single_choice(self) -> None:
        """First verification matches -> kept, quiz returned."""
        main_llm = make_fake_main_llm([build_single_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("single_choice"), make_context())

        assert result.outcome == "kept"
        assert result.reason == "matched"
        assert result.quiz is not None
        assert isinstance(result.quiz, SingleChoiceQuiz)
        assert result.quiz.correct_id == "b"
        # 1 main LLM call, 1 cheap LLM call
        assert len(main_llm.requests) == 1
        assert len(cheap_llm.requests) == 1
        # Metrics recorded
        counters = metrics.counters_named("quiz.generated")
        assert len(counters) == 1
        assert counters[0].labels == {"type": "single_choice", "outcome": "kept"}

    @pytest.mark.asyncio
    async def test_kept_multiple_choice(self) -> None:
        """Multiple choice quiz matches -> kept."""
        main_llm = make_fake_main_llm([build_multiple_choice_quiz()])
        cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["d", "a", "b"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("multiple_choice"), make_context())

        assert result.outcome == "kept"
        assert result.reason == "matched"
        assert isinstance(result.quiz, MultipleChoiceQuiz)
        assert len(main_llm.requests) == 1
        assert len(cheap_llm.requests) == 1
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "multiple_choice", "outcome": "kept"}

    @pytest.mark.asyncio
    async def test_kept_ordering(self) -> None:
        """Ordering quiz matches -> kept."""
        main_llm = make_fake_main_llm([build_ordering_quiz()])
        cheap_llm = make_fake_cheap_llm([ordering_answer(["a", "b", "c", "d"])])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("ordering"), make_context())

        assert result.outcome == "kept"
        assert result.reason == "matched"
        assert isinstance(result.quiz, OrderingQuiz)
        assert len(main_llm.requests) == 1
        assert len(cheap_llm.requests) == 1
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "ordering", "outcome": "kept"}

    @pytest.mark.asyncio
    async def test_kept_numeric(self) -> None:
        """Numeric quiz with correct recompute and solver match -> kept."""
        main_llm = make_fake_main_llm([build_numeric_quiz()])
        cheap_llm = make_fake_cheap_llm(
            [NumericSolverAnswer(numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source.")]
        )
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("numeric"), make_context())

        assert result.outcome == "kept"
        assert result.reason == "matched"
        assert isinstance(result.quiz, NumericQuiz)
        assert len(main_llm.requests) == 1
        assert len(cheap_llm.requests) == 1
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "numeric", "outcome": "kept"}


# ==============================================================================
# QUIZ GENERATOR TESTS - REWRITTEN
# ==============================================================================


class TestQuizGeneratorRewritten:
    @pytest.mark.asyncio
    async def test_rewritten_single_choice(self) -> None:
        """First mismatch, repair matches -> rewritten, repaired quiz returned."""
        first_quiz = build_single_choice_quiz()
        # First solver returns wrong answer
        solver1 = make_solver_answer(choice_ids=["a"])
        # Repair produces corrected quiz
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        # Second solver returns correct answer
        solver2 = make_solver_answer(choice_ids=["b"])

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("single_choice"), make_context())

        assert result.outcome == "rewritten"
        assert result.reason == "matched_after_repair"
        assert result.quiz is not None
        assert result.quiz is repaired_quiz  # The repaired one, not the first
        assert result.quiz.correct_id == "b"
        # 2 main LLM calls (gen + repair), 2 cheap LLM calls
        assert len(main_llm.requests) == 2
        assert len(cheap_llm.requests) == 2
        # First request is generation, second is repair
        assert main_llm.requests[0].purpose == "quiz_gen"
        assert main_llm.requests[1].purpose == "quiz_gen"
        # Repair request has 3 messages: original user, assistant quiz, user feedback
        assert len(main_llm.requests[1].messages) == 3
        assert main_llm.requests[1].messages[0].role == "user"
        assert main_llm.requests[1].messages[1].role == "assistant"
        assert main_llm.requests[1].messages[2].role == "user"
        # Feedback contains solver answer
        assert "<feedback>" in main_llm.requests[1].messages[2].content
        assert "<solver_answer>" in main_llm.requests[1].messages[2].content
        assert "choice_ids" in main_llm.requests[1].messages[2].content
        # Metrics
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "single_choice", "outcome": "rewritten"}

    @pytest.mark.asyncio
    async def test_rewritten_numeric(self) -> None:
        """Numeric quiz: first recompute ok but solver mismatch, repair matches."""
        first_quiz = build_numeric_quiz()
        solver1 = NumericSolverAnswer(
            numeric_answer=10.0, ambiguous=False, reasoning="Calculated from the source."
        )  # Wrong
        repaired_quiz = first_quiz.model_copy(update={"answer": 28.27})  # Corrected
        solver2 = NumericSolverAnswer(
            numeric_answer=28.27, ambiguous=False, reasoning="Calculated from the source."
        )  # Correct

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("numeric"), make_context())

        assert result.outcome == "rewritten"
        assert result.reason == "matched_after_repair"
        assert result.quiz is repaired_quiz
        assert len(main_llm.requests) == 2
        assert len(cheap_llm.requests) == 2
        repair = main_llm.requests[1].messages[2].content
        assert isinstance(repair, str)
        solver_json = repair.split("<solver_answer>", 1)[1].split("</solver_answer>", 1)[0]
        assert (
            json.loads(solver_json)
            == SolverAnswer(value=10.0, ambiguous=False, reasoning=solver1.reasoning).model_dump()
        )
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "numeric", "outcome": "rewritten"}


# ==============================================================================
# QUIZ GENERATOR TESTS - DROPPED
# ==============================================================================


class TestQuizGeneratorDropped:
    @pytest.mark.asyncio
    async def test_dropped_two_mismatches(self) -> None:
        """First mismatch, repair still mismatches -> dropped, quiz=None."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"])
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["c"])  # Still wrong

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("single_choice"), make_context())

        assert result.outcome == "dropped"
        assert result.reason == "mismatch"
        assert result.quiz is None
        assert len(main_llm.requests) == 2
        assert len(cheap_llm.requests) == 2
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "single_choice", "outcome": "dropped"}

    @pytest.mark.asyncio
    async def test_dropped_ambiguous_after_repair(self) -> None:
        """Repair results in ambiguous -> dropped."""
        first_quiz = build_single_choice_quiz()
        solver1 = make_solver_answer(choice_ids=["a"])
        repaired_quiz = first_quiz.model_copy(update={"correct_id": "b"})
        solver2 = make_solver_answer(choice_ids=["b"], ambiguous=True)

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([solver1, solver2])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("single_choice"), make_context())

        assert result.outcome == "dropped"
        assert result.reason == "ambiguous"
        assert result.quiz is None
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "single_choice", "outcome": "dropped"}


# ==============================================================================
# QUIZ GENERATOR TESTS - NUMERIC RECOMPUTE
# ==============================================================================


class TestQuizGeneratorNumericRecompute:
    @pytest.mark.asyncio
    async def test_dropped_numeric_recompute_mismatch_no_cheap_llm_called(self) -> None:
        """Numeric quiz with recompute mismatch -> dropped without calling cheap LLM."""
        first_quiz = build_numeric_quiz_mismatch()  # Steps give 4.0, answer is 5.0
        # Repair also has mismatch (different wrong answer)
        repaired_quiz = first_quiz.model_copy(update={"answer": 6.0})

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        # No answers for cheap_llm - should never be called
        cheap_llm = make_fake_cheap_llm([])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("numeric"), make_context())

        assert result.outcome == "dropped"
        assert result.reason.startswith("recompute_mismatch:")
        assert result.quiz is None
        assert len(main_llm.requests) == 2
        assert len(cheap_llm.requests) == 0  # Cheap LLM never called!
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "numeric", "outcome": "dropped"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("expr", ["1 / 0", "(-4) ** 0.5", "1 / (1e308 * 1e308)"])
    async def test_dropped_numeric_recompute_failed_no_cheap_llm_called(self, expr: str) -> None:
        """Numeric quiz with unsafe expression -> dropped without calling cheap LLM."""
        unsafe = Step(name="result", expr=expr, comment="Unsafe")
        first_quiz = build_numeric_quiz_unsafe_expr().model_copy(update={"steps": [unsafe]})
        still_unsafe = Step(name="result", expr="2 / 0", comment="Still unsafe")
        repaired_quiz = first_quiz.model_copy(update={"steps": [still_unsafe]})

        main_llm = make_fake_main_llm([first_quiz, repaired_quiz])
        cheap_llm = make_fake_cheap_llm([])
        metrics = make_recording_metrics()
        decision_log = DecisionLog(metrics=metrics)
        verifier = QuizVerifier(llm=cheap_llm)
        generator = QuizGenerator(llm=main_llm, verifier=verifier, decision_log=decision_log)

        result = await generator.generate(make_directive("numeric"), make_context())

        assert result.outcome == "dropped"
        assert result.reason.startswith("recompute_failed:")
        assert result.quiz is None
        assert len(main_llm.requests) == 2
        assert len(cheap_llm.requests) == 0  # Cheap LLM never called!
        repair_message = main_llm.requests[1].messages[-1].content
        assert isinstance(repair_message, str)
        assert "recompute_failed:" in repair_message
        counters = metrics.counters_named("quiz.generated")
        assert counters[0].labels == {"type": "numeric", "outcome": "dropped"}


@pytest.mark.parametrize("repair_succeeds", [True, False])
async def test_language_mismatch_uses_only_one_repair(repair_succeeds: bool) -> None:
    correct = build_single_choice_quiz()
    wrong_language = correct.model_copy(
        update={"explanation": "Париж является столицей Франции и находится в северной части страны."}
    )
    main_llm = make_fake_main_llm([wrong_language, correct if repair_succeeds else wrong_language])
    cheap_llm = make_fake_cheap_llm([make_solver_answer(choice_ids=["b"])] if repair_succeeds else [])
    metrics = make_recording_metrics()
    generator = QuizGenerator(
        llm=main_llm, verifier=QuizVerifier(llm=cheap_llm), decision_log=DecisionLog(metrics=metrics)
    )
    context = replace(
        make_context(),
        source_fragment="Paris is the capital of France. The capital of the United Kingdom is London.",
    )

    result = await generator.generate(make_directive("single_choice"), context)

    assert result.outcome == ("rewritten" if repair_succeeds else "dropped")
    assert result.reason == ("matched_after_repair" if repair_succeeds else "source_language_mismatch")
    assert len(main_llm.requests) == 2
    assert len(cheap_llm.requests) == int(repair_succeeds)
    message = main_llm.requests[1].messages[-1].content
    assert isinstance(message, str)
    assert "Rewrite these fields in the language of the source fragment: explanation." in message
    assert wrong_language.explanation not in message
    (counter,) = metrics.counters_named("quiz.generated")
    assert counter.labels == {"type": "single_choice", "outcome": result.outcome}


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
