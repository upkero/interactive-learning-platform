"""Tests for quiz view functions: public_view and answer_view."""

from collections.abc import Mapping
from math import isclose

import pytest
from pydantic import TypeAdapter

from src.app.contracts.quizzes.check_result import QuizCheckResult
from src.app.services.solver.quizzes.answer_keys import (
    MultipleChoiceKey,
    NumericKey,
    OrderingKey,
    SingleChoiceKey,
)
from src.app.services.solver.quizzes.schemas import (
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    SingleChoiceQuiz,
)
from src.app.services.solver.quizzes.views import answer_view, public_view

pytestmark = pytest.mark.unit


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


class TestPublicViewSingleChoice:
    def test_public_view_single_choice_returns_only_type_prompt_options(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="What is 2 + 2?",
            explanation="Addition: 2 + 2 = 4",
            options=[
                make_option("a", "3", "Misunderstanding addition: thinking 2 + 2 equals 3 instead of 4"),
                make_option("b", "4"),
                make_option("c", "5", "Thinking it's 2 + 3 instead of 2 + 2"),
            ],
            correct_id="b",
        )
        result = public_view(quiz)

        assert result == {
            "type": "single_choice",
            "prompt": "What is 2 + 2?",
            "options": [
                {"id": "a", "text": "3"},
                {"id": "b", "text": "4"},
                {"id": "c", "text": "5"},
            ],
        }

    def test_public_view_single_choice_no_correct_id_in_output(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="Question?",
            explanation="Answer.",
            options=[
                make_option("a", "A", "Why A is wrong answer for this question"),
                make_option("b", "B", "Why B is wrong answer for this question"),
                make_option("c", "C", "Why C is wrong answer for this question"),
            ],
            correct_id="a",
        )
        result = public_view(quiz)

        assert "correct_id" not in result
        assert "explanation" not in result
        assert "why_wrong" not in result

    def test_public_view_single_choice_no_why_wrong_in_options(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="Question?",
            explanation="Answer.",
            options=[
                make_option("a", "A", "This is wrong because... the student made a common mistake"),
                make_option("b", "B"),
                make_option("c", "C", "Another wrong option here"),
            ],
            correct_id="b",
        )
        result = public_view(quiz)

        for opt in result["options"]:
            assert "why_wrong" not in opt


class TestPublicViewMultipleChoice:
    def test_public_view_multiple_choice(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Select all that apply.",
            explanation="Correct answers are A and C.",
            options=[
                make_option("a", "A", "A is wrong because it's not the correct answer"),
                make_option("b", "B", "B is wrong because it's not the correct answer"),
                make_option("c", "C", "C is wrong because it's not the correct answer"),
                make_option("d", "D", "D is wrong because it's not the correct answer"),
            ],
            correct_ids=["a", "c"],
        )
        result = public_view(quiz)

        assert result == {
            "type": "multiple_choice",
            "prompt": "Select all that apply.",
            "options": [
                {"id": "a", "text": "A"},
                {"id": "b", "text": "B"},
                {"id": "c", "text": "C"},
                {"id": "d", "text": "D"},
            ],
        }

    def test_public_view_multiple_choice_no_correct_ids(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Question?",
            explanation="Answer.",
            options=[
                make_option("a", "A", "Why option A is the wrong answer here"),
                make_option("b", "B", "Why option B is the wrong answer here"),
                make_option("c", "C", "Why option C is the wrong answer here"),
                make_option("d", "D", "Why option D is the wrong answer here"),
            ],
            correct_ids=["a", "c"],
        )
        result = public_view(quiz)

        assert "correct_ids" not in result


class TestPublicViewOrdering:
    def test_public_view_ordering(self) -> None:
        quiz = OrderingQuiz(
            prompt="Order these steps.",
            explanation="Correct order is a, b, c.",
            items=[
                make_option("a", "Step A"),
                make_option("b", "Step B"),
                make_option("c", "Step C"),
            ],
            correct_order=["a", "b", "c"],
            common_mistakes=["a-c-b", "b-a-c"],
        )
        result = public_view(quiz)

        assert result == {
            "type": "ordering",
            "prompt": "Order these steps.",
            "items": [
                {"id": "a", "text": "Step A"},
                {"id": "b", "text": "Step B"},
                {"id": "c", "text": "Step C"},
            ],
        }

    def test_public_view_ordering_no_correct_order(self) -> None:
        quiz = OrderingQuiz(
            prompt="Question?",
            explanation="Answer.",
            items=[
                make_option("a", "A"),
                make_option("b", "B"),
                make_option("c", "C"),
            ],
            correct_order=["a", "b", "c"],
            common_mistakes=["a-c-b"],
        )
        result = public_view(quiz)

        assert "correct_order" not in result
        assert "common_mistakes" not in result


class TestPublicViewNumeric:
    def test_public_view_numeric(self) -> None:
        quiz = NumericQuiz(
            prompt="Calculate the area.",
            explanation="Use the formula.",
            given=[{"name": "r", "value": 3.0}],
            steps=[{"name": "area", "expr": "pi * r ** 2", "comment": ""}],
            answer=28.27,
            unit="cm²",
            common_mistakes=["area = pi * r"],
        )
        result = public_view(quiz)

        assert result == {
            "type": "numeric",
            "prompt": "Calculate the area.",
            "unit": "cm²",
        }

    def test_public_view_numeric_no_answer_steps_given_tolerance(self) -> None:
        quiz = NumericQuiz(
            prompt="Question?",
            explanation="Answer.",
            given=[{"name": "x", "value": 5.0}],
            steps=[
                {"name": "y", "expr": "x + 1", "comment": "Add one"},
            ],
            answer=6.0,
            tolerance=0.01,
            common_mistakes=["y = x"],
        )
        result = public_view(quiz)

        assert "answer" not in result
        assert "steps" not in result
        assert "given" not in result
        assert "tolerance" not in result
        assert "common_mistakes" not in result


class TestAnswerViewSingleChoice:
    def test_answer_view_single_choice_returns_correct_id_explanation_why_wrong(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="Question?",
            explanation="The answer is B.",
            options=[
                make_option("a", "A", "Choosing A suggests confusion with B"),
                make_option("b", "B"),
                make_option("c", "C", "C is a common misremembering"),
            ],
            correct_id="b",
        )
        result = answer_view(quiz)

        assert result == {
            "correct_id": "b",
            "explanation": "The answer is B.",
            "why_wrong": {
                "a": "Choosing A suggests confusion with B",
                "c": "C is a common misremembering",
            },
        }

    def test_answer_view_single_choice_correct_option_no_why_wrong(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="Question?",
            explanation="Answer.",
            options=[
                make_option("a", "A", "Why A is wrong answer for this quiz"),
                make_option("b", "B"),
                make_option("c", "C", "Why C is wrong answer for this quiz"),
            ],
            correct_id="b",
        )
        result = answer_view(quiz)

        assert "b" not in result["why_wrong"]

    def test_answer_view_single_choice_no_type(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="Q?",
            explanation="A.",
            options=[
                make_option("a", "A", "Why option A is the wrong answer"),
                make_option("b", "B", "Why option B is the wrong answer"),
                make_option("c", "C"),
            ],
            correct_id="c",
        )
        result = answer_view(quiz)

        assert "type" not in result


class TestAnswerViewMultipleChoice:
    def test_answer_view_multiple_choice_returns_correct_ids_explanation_why_wrong(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Select all correct.",
            explanation="Both A and C are correct.",
            options=[
                make_option("a", "A", "Wrong because the student chose incorrectly"),
                make_option("b", "B", "Also wrong because of misunderstanding"),
                make_option("c", "C"),
                make_option("d", "D", "D is incorrect because of error"),
            ],
            correct_ids=["a", "c"],
        )
        result = answer_view(quiz)

        assert result == {
            "correct_ids": ["a", "c"],
            "explanation": "Both A and C are correct.",
            "why_wrong": {
                "a": "Wrong because the student chose incorrectly",
                "b": "Also wrong because of misunderstanding",
                "d": "D is incorrect because of error",
            },
        }

    def test_answer_view_multiple_choice_no_type_no_prompt(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Q?",
            explanation="A.",
            options=[
                make_option("a", "A", "Why option A is the wrong answer"),
                make_option("b", "B", "Why option B is the wrong answer"),
                make_option("c", "C", "Why option C is the wrong answer"),
                make_option("d", "D", "Why option D is the wrong answer"),
            ],
            correct_ids=["a", "d"],
        )
        result = answer_view(quiz)

        assert "type" not in result
        assert "prompt" not in result
        assert "options" not in result


class TestAnswerViewOrdering:
    def test_answer_view_ordering_returns_correct_order_explanation_mistakes(self) -> None:
        quiz = OrderingQuiz(
            prompt="Order these.",
            explanation="The correct sequence is a, b, c.",
            items=[
                make_option("a", "First"),
                make_option("b", "Second"),
                make_option("c", "Third"),
            ],
            correct_order=["a", "b", "c"],
            common_mistakes=["reversed: c-b-a", "wrong: b-a-c"],
        )
        result = answer_view(quiz)

        assert result == {
            "correct_order": ["a", "b", "c"],
            "explanation": "The correct sequence is a, b, c.",
            "common_mistakes": ["reversed: c-b-a", "wrong: b-a-c"],
        }

    def test_answer_view_ordering_no_why_wrong(self) -> None:
        """Ordering items don't have why_wrong, but should have common_mistakes."""
        quiz = OrderingQuiz(
            prompt="Q?",
            explanation="A.",
            items=[
                make_option("a", "A"),
                make_option("b", "B"),
                make_option("c", "C"),
            ],
            correct_order=["a", "b", "c"],
            common_mistakes=["b-a-c"],
        )
        result = answer_view(quiz)

        assert "why_wrong" not in result


class TestAnswerViewNumeric:
    def test_answer_view_numeric_returns_answer_tolerance_given_steps_explanation_mistakes(self) -> None:
        quiz = NumericQuiz(
            prompt="Calculate.",
            explanation="The result is 42.",
            given=[{"name": "x", "value": 7.0}],
            steps=[
                {"name": "y", "expr": "x * 6", "comment": "Multiply by 6"},
                {"name": "result", "expr": "y + 0", "comment": "Final step"},
            ],
            answer=42.0,
            tolerance=0.01,
            common_mistakes=["result = 35", "result = 49"],
        )
        result = answer_view(quiz)

        assert result == {
            "answer": 42.0,
            "tolerance": 0.01,
            "given": [{"name": "x", "value": 7.0}],
            "steps": [
                {"name": "y", "expr": "x * 6", "comment": "Multiply by 6"},
                {"name": "result", "expr": "y + 0", "comment": "Final step"},
            ],
            "explanation": "The result is 42.",
            "common_mistakes": ["result = 35", "result = 49"],
        }


# ==============================================================================
# COMPATIBILITY WITH check_answer
# ==============================================================================


class TestCheckAnswerCompatibility:
    """Verify that public_view output and answer_view output work with check_answer."""

    def test_single_choice_compatible_with_check_answer(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="What is 2 + 2?",
            explanation="Addition: 2 + 2 = 4",
            options=[
                make_option("a", "3", "Misunderstanding addition: thinking 2 + 2 equals 3 instead of 4"),
                make_option("b", "4"),
                make_option("c", "5", "Thinking it's 2 + 3 instead of 2 + 2"),
            ],
            correct_id="b",
        )
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer_with_keys(public, answer, "b")
        assert result.is_correct is True

        result2 = check_answer_with_keys(public, answer, "a")
        assert result2.is_correct is False

    def test_multiple_choice_compatible_with_check_answer(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Select even numbers.",
            explanation="A and C are even.",
            options=[
                make_option("a", "2"),
                make_option("b", "3", "3 is not an even number, student may confuse even with odd"),
                make_option("c", "4"),
                make_option("d", "5", "5 is not an even number, student may confuse even with odd"),
            ],
            correct_ids=["a", "c"],
        )
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer_with_keys(public, answer, ["a", "c"])
        assert result.is_correct is True

        result2 = check_answer_with_keys(public, answer, ["a", "b"])
        assert result2.is_correct is False

    def test_ordering_compatible_with_check_answer(self) -> None:
        quiz = OrderingQuiz(
            prompt="Order: first, second, third.",
            explanation="Order is a, b, c.",
            items=[
                make_option("a", "First"),
                make_option("b", "Second"),
                make_option("c", "Third"),
            ],
            correct_order=["a", "b", "c"],
            common_mistakes=["b-a-c"],
        )
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer_with_keys(public, answer, ["a", "b", "c"])
        assert result.is_correct is True

        result2 = check_answer_with_keys(public, answer, ["a", "c", "b"])
        assert result2.is_correct is False

    def test_numeric_compatible_with_check_answer(self) -> None:
        quiz = NumericQuiz(
            prompt="2 + 2 = ?",
            explanation="4 is the answer.",
            given=[],
            steps=[{"name": "r", "expr": "2 + 2", "comment": "Add them"}],
            answer=4.0,
            tolerance=0.01,
            common_mistakes=["answer = 3"],
        )
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer_with_keys(public, answer, 4.0)
        assert result.is_correct is True

        result2 = check_answer_with_keys(public, answer, 4.005)
        assert result2.is_correct is True  # Within tolerance

        result3 = check_answer_with_keys(public, answer, 2.0)
        assert result3.is_correct is False


def check_answer_with_keys(
    quiz: Mapping[str, object],
    key: Mapping[str, object],
    answer: object,
) -> QuizCheckResult:
    """Simulate check_answer from quiz_check_service using the generated key types."""
    kind = quiz.get("type")

    match kind:
        case "single_choice":
            adapter = TypeAdapter(SingleChoiceKey)
        case "multiple_choice":
            adapter = TypeAdapter(MultipleChoiceKey)
        case "ordering":
            adapter = TypeAdapter(OrderingKey)
        case "numeric":
            adapter = TypeAdapter(NumericKey)
        case _:
            raise ValueError(f"Unknown quiz type: {kind}")

    parsed = adapter.validate_python(key)

    match parsed:
        case SingleChoiceKey():
            return QuizCheckResult(
                is_correct=str(answer) == parsed.correct_id,
                correct_answer=parsed.correct_id,
                explanation=parsed.explanation,
                option_explanations=parsed.why_wrong,
            )
        case MultipleChoiceKey():
            return QuizCheckResult(
                is_correct=set(answer) == set(parsed.correct_ids),
                correct_answer=parsed.correct_ids,
                explanation=parsed.explanation,
                option_explanations=parsed.why_wrong,
            )
        case OrderingKey():
            return QuizCheckResult(
                is_correct=list(answer) == parsed.correct_order,
                correct_answer=parsed.correct_order,
                explanation=parsed.explanation,
                option_explanations=parsed.common_mistakes,
            )
        case NumericKey():
            return QuizCheckResult(
                is_correct=isclose(float(answer), parsed.answer, rel_tol=parsed.tolerance, abs_tol=1e-9),
                correct_answer=parsed.answer,
                explanation=parsed.explanation,
                option_explanations=parsed.common_mistakes,
            )
