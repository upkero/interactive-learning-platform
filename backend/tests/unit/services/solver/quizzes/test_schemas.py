"""Tests for quiz schema validation."""


import pytest

from src.app.services.solver.quizzes.schemas import (
    QUIZ_SCHEMAS,
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    QuizAdapter,
    SingleChoiceQuiz,
)

pytestmark = pytest.mark.unit


# ==============================================================================
# VALID QUIZZES - positive tests
# ==============================================================================


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


class TestSingleChoiceQuizValid:
    def test_valid_single_choice_3_options(self) -> None:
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
        assert quiz.correct_id == "b"

    def test_valid_single_choice_6_options(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="Select the correct formula for quadratic equation.",
            explanation="The quadratic formula is x = (-b ± √(b²-4ac)) / 2a",
            options=[
                make_option("a", "x = b / a", "Confusion with linear equations, not quadratic formula"),
                make_option("b", "x = -b / a", "Missing square root and discriminant entirely"),
                make_option("c", "x = -b ± √(b²-4ac) / 2a", "Confusing the denominator placement"),
                make_option("d", "x = √(b²-4ac)", "Only taking the discriminant, not full formula"),
                make_option("e", "x = -b / (2a)", "Only using part of the correct formula"),
                make_option("f", "x = (-b + √(b²-4ac)) / 2a", "Forgetting the plus/minus symbol"),
            ],
            correct_id="c",
        )
        assert quiz.correct_id == "c"

    def test_valid_single_choice_with_why_wrong_min_length(self) -> None:
        quiz = SingleChoiceQuiz(
            prompt="What is the capital of France?",
            explanation="Paris is the capital of France.",
            options=[
                make_option(
                    "a",
                    "London",
                    "This is London, not France. This option represents a common confusion between the two countries and their capitals when learning geography",
                ),
                make_option("b", "Paris"),
                make_option(
                    "c", "Berlin", "C is Berlin instead of Paris, confusing European capitals"
                ),  # Wrong option needs why_wrong
            ],
            correct_id="b",
        )
        assert len(quiz.options) == 3


class TestMultipleChoiceQuizValid:
    def test_valid_multiple_2_correct(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Select all prime numbers.",
            explanation="2, 3, 5, 7 are prime numbers",
            options=[
                make_option("a", "2"),
                make_option("b", "3", "3 is not prime? No, it is prime"),
                make_option("c", "4", "4 = 2 × 2, not prime"),
                make_option("d", "5", "5 is prime"),
            ],
            correct_ids=["a", "b", "d"],
        )
        assert set(quiz.correct_ids) == {"a", "b", "d"}

    def test_valid_multiple_all_options_except_one(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Which are even numbers?",
            explanation="Even numbers are divisible by 2",
            options=[
                make_option("a", "2"),
                make_option("b", "3", "3 is not divisible by 2, it's an odd number"),
                make_option("c", "4"),
                make_option("d", "5", "5 is odd, not divisible by 2 evenly"),
            ],
            correct_ids=["a", "c"],
        )
        assert len(quiz.correct_ids) == 2


class TestOrderingQuizValid:
    def test_valid_ordering_3_items(self) -> None:
        quiz = OrderingQuiz(
            prompt="Order these steps of photosynthesis.",
            explanation="Light absorption → Calvin cycle → glucose production",
            items=[
                make_option("a", "Light absorption"),
                make_option("b", "Calvin cycle"),
                make_option("c", "Glucose production"),
            ],
            correct_order=["a", "b", "c"],
            common_mistakes=["a-b-c", "b-a-c"],
        )
        assert quiz.correct_order == ["a", "b", "c"]

    def test_valid_ordering_7_items(self) -> None:
        """Test for 7-item ordering (resolves ID range a..g)."""
        quiz = OrderingQuiz(
            prompt="Order these planets from the Sun.",
            explanation="Mercury, Venus, Earth, Mars, Jupiter, Saturn, Uranus",
            items=[
                make_option("a", "Mercury"),
                make_option("b", "Venus"),
                make_option("c", "Earth"),
                make_option("d", "Mars"),
                make_option("e", "Jupiter"),
                make_option("f", "Saturn"),
                make_option("g", "Uranus"),
            ],
            correct_order=["a", "b", "c", "d", "e", "f", "g"],
            common_mistakes=["a-b-c-d-e-f-g"],
        )
        assert quiz.correct_order == ["a", "b", "c", "d", "e", "f", "g"]


class TestNumericQuizValid:
    def test_valid_numeric_simple(self) -> None:
        quiz = NumericQuiz(
            prompt="What is 2 + 2?",
            explanation="Simple addition: 2 + 2 = 4",
            given=[],
            steps=[{"name": "result", "expr": "2 + 2", "comment": "Add the numbers"}],
            answer=4.0,
            unit="",
            tolerance=0.01,
            common_mistakes=["result = 3", "result = 5"],
        )
        assert quiz.answer == 4.0

    def test_valid_numeric_with_given_and_steps(self) -> None:
        quiz = NumericQuiz(
            prompt="Calculate the area of a circle with radius r.",
            explanation="Area = π × r²",
            given=[{"name": "r", "value": 3.0, "unit": ""}],
            steps=[
                {"name": "area", "expr": "pi * r ** 2", "comment": "Area formula"},
            ],
            answer=28.274333882308138,
            unit="cm²",
            tolerance=0.001,
            common_mistakes=["area = pi * r", "area = r ** 2"],
        )
        assert quiz.tolerance == 0.001

    def test_valid_numeric_custom_tolerance(self) -> None:
        quiz = NumericQuiz(
            prompt="Solve for x: 2x = 10",
            explanation="Divide both sides by 2",
            given=[],
            steps=[{"name": "x", "expr": "10 / 2", "comment": "Solving"}],
            answer=5.0,
            common_mistakes=["x = 20"],
        )
        assert quiz.tolerance == 0.01  # default


# ==============================================================================
# DISCRIMINATED UNION - Quiz adapter tests
# ==============================================================================


class TestQuizAdapter:
    def test_adapter_validates_single_choice(self) -> None:
        data = {
            "type": "single_choice",
            "prompt": "What is 2 + 2?",
            "explanation": "4 is the correct answer.",
            "options": [
                {
                    "id": "a",
                    "text": "3",
                    "why_wrong": "Misunderstanding addition: thinking 2 + 2 equals 3 instead of 4",
                },
                {"id": "b", "text": "4"},
                {"id": "c", "text": "5", "why_wrong": "Thinking it's 2 + 3 instead of 2 + 2"},
            ],
            "correct_id": "b",
        }
        quiz = QuizAdapter.validate_python(data)
        assert quiz.type == "single_choice"
        assert quiz.correct_id == "b"

    def test_adapter_validates_multiple_choice(self) -> None:
        data = {
            "type": "multiple_choice",
            "prompt": "Select all even numbers.",
            "explanation": "2 and 4 are even.",
            "options": [
                {"id": "a", "text": "2"},
                {"id": "b", "text": "3", "why_wrong": "3 is not an even number, student may confuse even with odd"},
                {"id": "c", "text": "4"},
                {"id": "d", "text": "5", "why_wrong": "5 is not an even number, student may confuse even with odd"},
            ],
            "correct_ids": ["a", "c"],
        }
        quiz = QuizAdapter.validate_python(data)
        assert quiz.type == "multiple_choice"
        assert quiz.correct_ids == ["a", "c"]

    def test_adapter_validates_ordering(self) -> None:
        data = {
            "type": "ordering",
            "prompt": "Order these steps.",
            "explanation": "Correct order is a, b, c.",
            "items": [
                {"id": "a", "text": "First"},
                {"id": "b", "text": "Second"},
                {"id": "c", "text": "Third"},
            ],
            "correct_order": ["a", "b", "c"],
            "common_mistakes": ["a-c-b"],
        }
        quiz = QuizAdapter.validate_python(data)
        assert quiz.type == "ordering"

    def test_adapter_validates_numeric(self) -> None:
        data = {
            "type": "numeric",
            "prompt": "What is 2 + 2?",
            "explanation": "Addition gives 4.",
            "given": [],
            "steps": [{"name": "result", "expr": "2 + 2", "comment": "Add"}],
            "answer": 4.0,
            "tolerance": 0.01,
            "common_mistakes": ["result = 3"],
        }
        quiz = QuizAdapter.validate_python(data)
        assert quiz.type == "numeric"
        assert quiz.answer == 4.0


class TestQUIZ_SCHEMAS:
    def test_dict_maps_types_to_models(self) -> None:
        assert "single_choice" in QUIZ_SCHEMAS
        assert "multiple_choice" in QUIZ_SCHEMAS
        assert "ordering" in QUIZ_SCHEMAS
        assert "numeric" in QUIZ_SCHEMAS
        assert QUIZ_SCHEMAS["single_choice"] is SingleChoiceQuiz
        assert QUIZ_SCHEMAS["multiple_choice"] is MultipleChoiceQuiz
        assert QUIZ_SCHEMAS["ordering"] is OrderingQuiz
        assert QUIZ_SCHEMAS["numeric"] is NumericQuiz


# ==============================================================================
# INVALID QUIZZES - negative tests
# ==============================================================================


class TestSingleChoiceQuizInvalid:
    def test_invalid_wrong_option_no_why_wrong(self) -> None:
        with pytest.raises(ValueError):
            SingleChoiceQuiz(
                prompt="What is 2 + 2?",
                explanation="4 is the answer.",
                options=[
                    make_option("a", "3"),  # No why_wrong
                    make_option("b", "4"),
                    make_option("c", "5", "Correct answer"),
                ],
                correct_id="b",
            )

    def test_invalid_why_wrong_too_short(self) -> None:
        with pytest.raises(ValueError, match="why_wrong"):
            SingleChoiceQuiz(
                prompt="What is 2 + 2?",
                explanation="4 is the answer.",
                options=[
                    make_option("a", "3", "short"),  # Less than 20 chars
                    make_option("b", "4"),
                    make_option("c", "5", "Correct answer"),
                ],
                correct_id="b",
            )

    def test_invalid_correct_id_not_in_options(self) -> None:
        with pytest.raises(ValueError, match="correct_id"):
            SingleChoiceQuiz(
                prompt="Question?",
                explanation="Answer.",
                options=[
                    make_option("a", "Option A"),
                    make_option("b", "Option B"),
                    make_option("c", "Option C"),
                ],
                correct_id="d",
            )

    def test_invalid_duplicate_option_ids(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            SingleChoiceQuiz(
                prompt="Question?",
                explanation="Answer.",
                options=[
                    make_option("a", "Option A"),
                    make_option("a", "Option A duplicate"),  # Duplicate id
                    make_option("c", "Option C"),
                ],
                correct_id="a",
            )

    def test_invalid_options_too_few(self) -> None:
        with pytest.raises(ValueError):
            SingleChoiceQuiz(
                prompt="Question?",
                explanation="Answer.",
                options=[
                    make_option("a", "A"),
                    make_option("b", "B"),
                ],
                correct_id="a",
            )

    def test_invalid_options_too_many(self) -> None:
        with pytest.raises(ValueError):
            SingleChoiceQuiz(
                prompt="Question?",
                explanation="Answer.",
                options=[
                    make_option(str(i), f"Option {i}")
                    for i in range(7)  # More than 6
                ],
                correct_id="a",
            )


class TestMultipleChoiceQuizInvalid:
    def test_invalid_only_one_correct(self) -> None:
        with pytest.raises(ValueError):
            MultipleChoiceQuiz(
                prompt="Select correct answers.",
                explanation="Answer.",
                options=[
                    make_option("a", "A correct", "Why A is correct"),
                    make_option("b", "B wrong", "B is wrong"),
                    make_option("c", "C wrong", "C is wrong"),
                    make_option("d", "D wrong", "D is wrong"),
                ],
                correct_ids=["a"],  # Only 1 correct
            )

    def test_invalid_all_options_correct(self) -> None:
        with pytest.raises(ValueError, match="all options correct"):
            MultipleChoiceQuiz(
                prompt="Select all correct answers.",
                explanation="All are correct.",
                options=[
                    make_option("a", "A", "why a"),
                    make_option("b", "B", "why b"),
                    make_option("c", "C", "why c"),
                    make_option("d", "D", "why d"),
                ],
                correct_ids=["a", "b", "c", "d"],  # All correct
            )


class TestOrderingQuizInvalid:
    def test_invalid_correct_order_not_permutation(self) -> None:
        with pytest.raises(ValueError, match="permutation"):
            OrderingQuiz(
                prompt="Order items.",
                explanation="Correct order.",
                items=[
                    make_option("a", "A"),
                    make_option("b", "B"),
                    make_option("c", "C"),
                ],
                correct_order=["a", "b"],  # Missing 'c'
                common_mistakes=["a-b-c"],
            )

    def test_invalid_wrong_option_why_wrong_too_short(self) -> None:
        with pytest.raises(ValueError, match="why_wrong.*20"):
            OrderingQuiz(
                prompt="Order items.",
                explanation="Correct order.",
                items=[
                    make_option("a", "A"),
                    make_option("b", "B", "short"),  # < 20 chars
                    make_option("c", "C"),
                ],
                correct_order=["a", "b", "c"],
                common_mistakes=["a-c-b"],
            )


class TestNumericQuizInvalid:
    def test_invalid_tolerance_too_high(self) -> None:
        with pytest.raises(ValueError, match="tolerance"):
            NumericQuiz(
                prompt="Question?",
                explanation="Answer.",
                given=[],
                steps=[{"name": "x", "expr": "1", "comment": ""}],
                answer=1.0,
                tolerance=0.2,  # > 0.1
                common_mistakes=["x = 2"],
            )

    def test_invalid_tolerance_zero_or_negative(self) -> None:
        with pytest.raises(ValueError, match="tolerance"):
            NumericQuiz(
                prompt="Question?",
                explanation="Answer.",
                given=[],
                steps=[{"name": "x", "expr": "1", "comment": ""}],
                answer=1.0,
                tolerance=0.0,  # Not > 0
                common_mistakes=["x = 2"],
            )

    def test_invalid_given_name_uppercase(self) -> None:
        with pytest.raises(ValueError, match="name"):
            NumericQuiz(
                prompt="Question?",
                explanation="Answer.",
                given=[{"name": "Value", "value": 1.0}],
                steps=[{"name": "result", "expr": "Value", "comment": ""}],
                answer=1.0,
                common_mistakes=["result = 2"],
            )

    def test_invalid_step_name_shadows_given(self) -> None:
        with pytest.raises(ValueError, match="shadow"):
            NumericQuiz(
                prompt="Question?",
                explanation="Answer.",
                given=[{"name": "r", "value": 3.0}],
                steps=[{"name": "r", "expr": "r * 2", "comment": ""}],  # Shadows 'r'
                answer=6.0,
                common_mistakes=["r = 2"],
            )

    def test_invalid_step_name_with_hyphen(self) -> None:
        with pytest.raises(ValueError, match="name"):
            NumericQuiz(
                prompt="Question?",
                explanation="Answer.",
                given=[],
                steps=[{"name": "my-value", "expr": "1", "comment": ""}],  # Hyphen not allowed
                answer=1.0,
                common_mistakes=["result = 2"],
            )


class TestOptionIdRange:
    def test_single_choice_valid_id_g(self) -> None:
        """Single choice max 6 options, but ID 'g' is valid pattern."""
        quiz = SingleChoiceQuiz(
            prompt="Question?",
            explanation="Answer.",
            options=[
                make_option("a", "A", "Why A is wrong answer for this question"),
                make_option("b", "B", "Why B is wrong answer for this question"),
                make_option("c", "C", "Why C is wrong answer for this question"),
                make_option("d", "D", "Why D is wrong answer for this question"),
                make_option("e", "E", "Why E is wrong answer for this question"),
                make_option("f", "F", "Why F is wrong answer for this question"),
            ],
            correct_id="e",
        )
        assert quiz.correct_id == "e"

    def test_ordering_valid_id_g(self) -> None:
        """Ordering can have 7 items with ids a..g."""
        quiz = OrderingQuiz(
            prompt="Order items.",
            explanation="Correct order.",
            items=[
                make_option("a", "A"),
                make_option("b", "B"),
                make_option("c", "C"),
                make_option("d", "D"),
                make_option("e", "E"),
                make_option("f", "F"),
                make_option("g", "G"),
            ],
            correct_order=["a", "b", "c", "d", "e", "f", "g"],
            common_mistakes=["a-b-c-d-e-f-g"],
        )
        assert len(quiz.items) == 7


class TestExtraForbidden:
    def test_schema_rejects_extra_fields(self) -> None:
        with pytest.raises(ValueError, match="extra"):
            SingleChoiceQuiz(
                prompt="Question?",
                explanation="Answer.",
                options=[
                    make_option("a", "A"),
                    make_option("b", "B"),
                    make_option("c", "C"),
                ],
                correct_id="a",
                extra_field="not allowed",
            )


class TestRequiredFields:
    def test_missing_prompt_rejected(self) -> None:
        with pytest.raises(ValueError):
            SingleChoiceQuiz(
                options=[
                    make_option("a", "A"),
                    make_option("b", "B"),
                    make_option("c", "C"),
                ],
                correct_id="a",
                explanation="Answer.",
            )

    def test_missing_explanation_rejected(self) -> None:
        with pytest.raises(ValueError):
            SingleChoiceQuiz(
                prompt="Question?",
                options=[
                    make_option("a", "A"),
                    make_option("b", "B"),
                    make_option("c", "C"),
                ],
                correct_id="a",
            )
