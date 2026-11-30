"""Tests for quiz view functions: public_view and answer_view."""

import pytest
from pydantic import TypeAdapter

from src.app.schemas.parts import QuizOut
from src.app.services.documents.quiz_check_service import check_answer
from src.app.services.solver.quizzes.schemas import (
    Given,
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    SingleChoiceQuiz,
    Step,
)
from src.app.services.solver.quizzes.views import answer_view, public_view

pytestmark = pytest.mark.unit

_API_QUIZ = TypeAdapter(QuizOut)
QuizType = SingleChoiceQuiz | MultipleChoiceQuiz | OrderingQuiz | NumericQuiz


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


def make_given(name: str, value: float, unit: str = "") -> Given:
    return Given(name=name, value=value, unit=unit)


def make_step(name: str, expr: str, comment: str) -> Step:
    return Step(name=name, expr=expr, comment=comment)


def make_single_choice_quiz(correct_id: str = "b") -> SingleChoiceQuiz:
    # Provide why_wrong for all options that could be wrong depending on correct_id
    options = [
        make_option("a", "3", "Misunderstanding addition: thinking 2 + 2 equals 3 instead of 4"),
        make_option("b", "4", "Misunderstanding addition: thinking 2 + 2 equals 4 instead of the correct answer"),
        make_option("c", "5", "Thinking it's 2 + 3 instead of 2 + 2"),
    ]
    return SingleChoiceQuiz(
        prompt="What is 2 + 2?",
        explanation="Addition: 2 + 2 = 4",
        options=options,
        correct_id=correct_id,
    )


def make_multiple_choice_quiz(correct_ids: list[str] | None = None) -> MultipleChoiceQuiz:
    if correct_ids is None:
        correct_ids = ["a", "c"]
    return MultipleChoiceQuiz(
        prompt="Select all even numbers.",
        explanation="A and C are even.",
        options=[
            make_option("a", "2"),
            make_option("b", "3", "3 is not an even number, student may confuse even with odd"),
            make_option("c", "4"),
            make_option("d", "5", "5 is not an even number, student may confuse even with odd"),
        ],
        correct_ids=correct_ids,
    )


def make_ordering_quiz() -> OrderingQuiz:
    return OrderingQuiz(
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


def make_numeric_quiz() -> NumericQuiz:
    return NumericQuiz(
        prompt="2 + 2 = ?",
        explanation="4 is the answer.",
        given=[],
        steps=[make_step("r", "2 + 2", "Add them")],
        answer=4.0,
        tolerance=0.01,
        common_mistakes=["answer = 3"],
    )


class TestPublicViewSingleChoice:
    def test_public_view_single_choice_returns_only_type_prompt_options(self) -> None:
        quiz = make_single_choice_quiz()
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
        quiz = make_single_choice_quiz("a")
        result = public_view(quiz)

        assert "correct_id" not in result
        assert "explanation" not in result
        assert "why_wrong" not in result

    def test_public_view_single_choice_no_why_wrong_in_options(self) -> None:
        quiz = make_single_choice_quiz("b")
        result = public_view(quiz)

        assert result["type"] == "single_choice"
        for opt in result["options"]:
            assert "why_wrong" not in opt


class TestPublicViewMultipleChoice:
    def test_public_view_multiple_choice(self) -> None:
        quiz = make_multiple_choice_quiz()
        result = public_view(quiz)

        assert result == {
            "type": "multiple_choice",
            "prompt": "Select all even numbers.",
            "options": [
                {"id": "a", "text": "2"},
                {"id": "b", "text": "3"},
                {"id": "c", "text": "4"},
                {"id": "d", "text": "5"},
            ],
        }

    def test_public_view_multiple_choice_no_correct_ids(self) -> None:
        quiz = make_multiple_choice_quiz()
        result = public_view(quiz)

        assert "correct_ids" not in result


class TestPublicViewOrdering:
    def test_public_view_ordering(self) -> None:
        quiz = make_ordering_quiz()
        result = public_view(quiz)

        assert result == {
            "type": "ordering",
            "prompt": "Order: first, second, third.",
            "items": [
                {"id": "a", "text": "First"},
                {"id": "b", "text": "Second"},
                {"id": "c", "text": "Third"},
            ],
        }

    def test_public_view_ordering_no_correct_order(self) -> None:
        quiz = make_ordering_quiz()
        result = public_view(quiz)

        assert "correct_order" not in result
        assert "common_mistakes" not in result


class TestPublicViewNumeric:
    def test_public_view_numeric(self) -> None:
        quiz = make_numeric_quiz()
        quiz.unit = "cm²"
        result = public_view(quiz)

        assert result == {
            "type": "numeric",
            "prompt": "2 + 2 = ?",
            "unit": "cm²",
        }

    def test_public_view_numeric_no_answer_steps_given_tolerance(self) -> None:
        quiz = NumericQuiz(
            prompt="Question?",
            explanation="Answer.",
            given=[make_given("x", 5.0)],
            steps=[make_step("y", "x + 1", "Add one")],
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
        quiz = make_single_choice_quiz()
        result = answer_view(quiz)

        assert result == {
            "correct_id": "b",
            "explanation": "Addition: 2 + 2 = 4",
            "why_wrong": {
                "a": "Misunderstanding addition: thinking 2 + 2 equals 3 instead of 4",
                "c": "Thinking it's 2 + 3 instead of 2 + 2",
            },
        }

    def test_answer_view_single_choice_correct_option_no_why_wrong(self) -> None:
        quiz = make_single_choice_quiz("b")
        result = answer_view(quiz)

        explanations = result.get("why_wrong")
        assert isinstance(explanations, dict)
        assert "b" not in explanations

    def test_answer_view_single_choice_no_type(self) -> None:
        quiz = make_single_choice_quiz("c")
        result = answer_view(quiz)

        assert "type" not in result


class TestAnswerViewMultipleChoice:
    def test_answer_view_multiple_choice_returns_correct_ids_explanation_why_wrong(self) -> None:
        quiz = make_multiple_choice_quiz()
        result = answer_view(quiz)

        assert result == {
            "correct_ids": ["a", "c"],
            "explanation": "A and C are even.",
            "why_wrong": {
                "b": "3 is not an even number, student may confuse even with odd",
                "d": "5 is not an even number, student may confuse even with odd",
            },
        }

    def test_answer_view_multiple_choice_no_type_no_prompt(self) -> None:
        quiz = make_multiple_choice_quiz()
        result = answer_view(quiz)

        assert "type" not in result
        assert "prompt" not in result
        assert "options" not in result


class TestAnswerViewOrdering:
    def test_answer_view_ordering_returns_correct_order_explanation_mistakes(self) -> None:
        quiz = make_ordering_quiz()
        result = answer_view(quiz)

        assert result == {
            "correct_order": ["a", "b", "c"],
            "explanation": "Order is a, b, c.",
            "common_mistakes": ["b-a-c"],
        }

    def test_answer_view_ordering_no_why_wrong(self) -> None:
        """Ordering items don't have why_wrong, but should have common_mistakes."""
        quiz = make_ordering_quiz()
        result = answer_view(quiz)

        assert "why_wrong" not in result


class TestAnswerViewNumeric:
    def test_answer_view_numeric_returns_answer_tolerance_given_steps_explanation_mistakes(self) -> None:
        quiz = NumericQuiz(
            prompt="Calculate.",
            explanation="The result is 42.",
            given=[make_given("x", 7.0, "m")],
            steps=[
                make_step("y", "x * 6", "Multiply by 6"),
                make_step("result", "y + 0", "Final step"),
            ],
            answer=42.0,
            tolerance=0.01,
            common_mistakes=["result = 35", "result = 49"],
        )
        result = answer_view(quiz)

        assert result == {
            "answer": 42.0,
            "tolerance": 0.01,
            "given": [{"name": "x", "value": 7.0, "unit": "m"}],
            "steps": [
                {"name": "y", "expr": "x * 6", "comment": "Multiply by 6"},
                {"name": "result", "expr": "y + 0", "comment": "Final step"},
            ],
            "explanation": "The result is 42.",
            "common_mistakes": ["result = 35", "result = 49"],
        }


class TestCheckAnswerCompatibility:
    """Verify that public_view output and answer_view output work with check_answer."""

    def test_single_choice_compatible_with_check_answer(self) -> None:
        quiz = make_single_choice_quiz()
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer(public, answer, "b")
        assert result.is_correct is True

        result2 = check_answer(public, answer, "a")
        assert result2.is_correct is False

    def test_multiple_choice_compatible_with_check_answer(self) -> None:
        quiz = make_multiple_choice_quiz()
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer(public, answer, ["a", "c"])
        assert result.is_correct is True

        result2 = check_answer(public, answer, ["a", "b"])
        assert result2.is_correct is False

    def test_ordering_compatible_with_check_answer(self) -> None:
        quiz = make_ordering_quiz()
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer(public, answer, ["a", "b", "c"])
        assert result.is_correct is True

        result2 = check_answer(public, answer, ["a", "c", "b"])
        assert result2.is_correct is False

    def test_numeric_compatible_with_check_answer(self) -> None:
        quiz = make_numeric_quiz()
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer(public, answer, 4.0)
        assert result.is_correct is True

        result2 = check_answer(public, answer, 4.005)
        assert result2.is_correct is True

        result3 = check_answer(public, answer, 2.0)
        assert result3.is_correct is False

    def test_numeric_tolerance_edge_case(self) -> None:
        """Test numeric tolerance at boundary."""
        quiz = NumericQuiz(
            prompt="Calculate.",
            explanation="Answer is 10.",
            given=[],
            steps=[make_step("r", "10", "Value")],
            answer=10.0,
            tolerance=0.01,
            common_mistakes=["result = 9"],
        )
        public = public_view(quiz)
        answer = answer_view(quiz)

        result = check_answer(public, answer, 10.005)
        assert result.is_correct is True

        result2 = check_answer(public, answer, 10.2)
        assert result2.is_correct is False


class TestApiSchemaCompatibility:
    """The public view must satisfy the API schema of GET /parts (story 1.4).

    The page assembler (story 2.7) adds ``key`` and ``ref`` to the public
    view; everything else must already match the client-facing schema.
    """

    @pytest.mark.parametrize(
        "quiz",
        [
            make_single_choice_quiz(),
            make_multiple_choice_quiz(),
            make_ordering_quiz(),
            make_numeric_quiz(),
        ],
        ids=["single_choice", "multiple_choice", "ordering", "numeric"],
    )
    def test_public_view_validates_as_api_quiz(self, quiz: QuizType) -> None:
        payload = {**public_view(quiz), "key": "a1b2c3d4e5f6", "ref": "q1"}

        validated = _API_QUIZ.validate_python(payload)

        assert validated.key == "a1b2c3d4e5f6"
        assert validated.ref == "q1"
        assert validated.type == quiz.type

    @pytest.mark.parametrize(
        "quiz",
        [
            make_single_choice_quiz(),
            make_multiple_choice_quiz(),
            make_ordering_quiz(),
            make_numeric_quiz(),
        ],
        ids=["single_choice", "multiple_choice", "ordering", "numeric"],
    )
    def test_public_view_carries_no_key_fields(self, quiz: QuizType) -> None:
        payload = {**public_view(quiz), "key": "a1b2c3d4e5f6", "ref": "q1"}

        assert "correct_id" not in payload
        assert "correct_ids" not in payload
        assert "correct_order" not in payload
        assert "answer" not in payload
        assert "tolerance" not in payload
        assert "given" not in payload
        assert "steps" not in payload
        assert "explanation" not in payload
        assert "why_wrong" not in payload
        assert "common_mistakes" not in payload
