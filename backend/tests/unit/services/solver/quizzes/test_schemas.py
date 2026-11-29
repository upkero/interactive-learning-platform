"""Tests for quiz schema validation."""

import pytest
from pydantic import BaseModel

from src.app.services.solver.quizzes.schemas import (
    QUIZ_SCHEMAS,
    Given,
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    QuizAdapter,
    SingleChoiceQuiz,
    Step,
)

pytestmark = pytest.mark.unit


def make_option(id: str, text: str, why_wrong: str | None = None) -> Option:
    return Option(id=id, text=text, why_wrong=why_wrong)


def make_given(name: str, value: float, unit: str = "") -> Given:
    return Given(name=name, value=value, unit=unit)


def make_step(name: str, expr: str, comment: str) -> Step:
    return Step(name=name, expr=expr, comment=comment)


class TestSingleChoiceQuizValid:
    @pytest.mark.parametrize("num_options", [3, 6])
    def test_valid_single_choice(self, num_options: int) -> None:
        if num_options == 3:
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
        else:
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
        assert quiz.correct_id in ("b", "c")


class TestMultipleChoiceQuizValid:
    def test_valid_multiple(self) -> None:
        quiz = MultipleChoiceQuiz(
            prompt="Select all prime numbers.",
            explanation="2, 3, 5, 7 are prime numbers",
            options=[
                make_option("a", "2"),
                make_option("b", "3", "3 is not prime? No, it is prime"),
                make_option("c", "4", "4 = 2 x 2, not prime"),
                make_option("d", "5", "5 is prime"),
            ],
            correct_ids=["a", "b", "d"],
        )
        assert set(quiz.correct_ids) == {"a", "b", "d"}


class TestOrderingQuizValid:
    @pytest.mark.parametrize("num_items", [3, 7])
    def test_valid_ordering(self, num_items: int) -> None:
        if num_items == 3:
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
        else:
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
        assert quiz.correct_order


class TestNumericQuizValid:
    @pytest.mark.parametrize(
        "case",
        [
            (
                "simple",
                {
                    "prompt": "What is 2 + 2?",
                    "explanation": "Simple addition: 2 + 2 = 4",
                    "given": [],
                    "steps": [make_step("result", "2 + 2", "Add the numbers")],
                    "answer": 4.0,
                    "unit": "",
                    "tolerance": 0.01,
                    "common_mistakes": ["result = 3", "result = 5"],
                },
            ),
            (
                "with_given",
                {
                    "prompt": "Calculate the area of a circle with radius r.",
                    "explanation": "Area = pi * r^2",
                    "given": [make_given("r", 3.0, "cm")],
                    "steps": [make_step("area", "pi * r ** 2", "Area formula")],
                    "answer": 28.274333882308138,
                    "unit": "cm²",
                    "tolerance": 0.001,
                    "common_mistakes": ["area = pi * r", "area = r ** 2"],
                },
            ),
        ],
    )
    def test_valid_numeric(self, case: tuple[str, dict[str, object]]) -> None:
        _, kwargs = case
        quiz = NumericQuiz(**kwargs)
        assert quiz.answer > 0


class TestQuizAdapter:
    @pytest.mark.parametrize("quiz_type", ["single_choice", "multiple_choice", "ordering", "numeric"])
    def test_adapter_validates(self, quiz_type: str) -> None:
        data: dict[str, object] = {
            "type": quiz_type,
            "prompt": "Test prompt",
            "explanation": "Test explanation",
        }
        if quiz_type == "single_choice":
            data.update(
                {
                    "options": [
                        {"id": "a", "text": "1", "why_wrong": "Why wrong a is incorrect choice here"},
                        {"id": "b", "text": "2"},
                        {"id": "c", "text": "3", "why_wrong": "Why wrong c is incorrect choice here"},
                    ],
                    "correct_id": "b",
                }
            )
        elif quiz_type == "multiple_choice":
            data.update(
                {
                    "options": [
                        {"id": "a", "text": "1"},
                        {"id": "b", "text": "2", "why_wrong": "Why wrong b is incorrect choice here"},
                        {"id": "c", "text": "3"},
                        {"id": "d", "text": "4", "why_wrong": "Why wrong d is incorrect choice here"},
                    ],
                    "correct_ids": ["a", "c"],
                }
            )
        elif quiz_type == "ordering":
            data.update(
                {
                    "items": [
                        {"id": "a", "text": "First"},
                        {"id": "b", "text": "Second"},
                        {"id": "c", "text": "Third"},
                    ],
                    "correct_order": ["a", "b", "c"],
                    "common_mistakes": ["a-c-b"],
                }
            )
        else:
            data.update(
                {
                    "given": [],
                    "steps": [{"name": "result", "expr": "2 + 2", "comment": "Add"}],
                    "answer": 4.0,
                    "tolerance": 0.01,
                    "common_mistakes": ["result = 3"],
                }
            )
        quiz = QuizAdapter.validate_python(data)
        assert quiz.type == quiz_type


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


class TestSingleChoiceQuizInvalid:
    def _make_base(self, **overrides: object) -> dict[str, object]:
        base: dict[str, object] = {
            "prompt": "Q?",
            "explanation": "A.",
            "options": [
                make_option("a", "A", "Why a is wrong"),
                make_option("b", "B", "Why b is wrong"),
                make_option("c", "C", "Why c is wrong"),
            ],
            "correct_id": "a",
        }
        base.update(overrides)
        return base

    @pytest.mark.parametrize(
        "case",
        [
            (
                "no_why_wrong",
                {
                    "options": [make_option("a", "3"), make_option("b", "4"), make_option("c", "5", "Correct answer")],
                    "correct_id": "b",
                },
            ),
            (
                "why_wrong_too_short",
                {
                    "options": [
                        make_option("a", "3", "short"),
                        make_option("b", "4"),
                        make_option("c", "5", "Correct answer"),
                    ],
                    "correct_id": "b",
                    "match": "why_wrong",
                },
            ),
            (
                "correct_id_not_in_options",
                {
                    "options": [make_option("a", "A"), make_option("b", "B"), make_option("c", "C")],
                    "correct_id": "d",
                    "match": "correct_id",
                },
            ),
            (
                "duplicate_option_ids",
                {
                    "options": [make_option("a", "A"), make_option("a", "A dup"), make_option("c", "C")],
                    "correct_id": "a",
                    "match": "unique",
                },
            ),
            ("too_few_options", {"options": [make_option("a", "A"), make_option("b", "B")], "correct_id": "a"}),
            (
                "too_many_options",
                {"options": [make_option(chr(ord("a") + i), f"O{i}") for i in range(7)], "correct_id": "a"},
            ),
            ("empty_prompt", {"prompt": ""}),
            ("empty_explanation", {"explanation": ""}),
        ],
    )
    def test_invalid(self, case: tuple[str, dict[str, object]]) -> None:
        _name, kwargs = case[0], case[1]
        match = kwargs.pop("match", None)
        if match is not None:
            match = str(match)
        with pytest.raises(ValueError, match=match):
            SingleChoiceQuiz(**self._make_base(**kwargs))

    @pytest.mark.parametrize("why_wrong", [" " * 20, "wrong".ljust(20), "\t\n" * 10])
    def test_reject_whitespace_as_explanation(self, why_wrong: str) -> None:
        options = [
            make_option("a", "A"),
            make_option("b", "B", why_wrong),
            make_option("c", "C", "This option reflects a common misunderstanding."),
        ]
        with pytest.raises(ValueError, match="why_wrong"):
            SingleChoiceQuiz(prompt="Which option?", explanation="The answer is A.", options=options, correct_id="a")

    def test_empty_option_text(self) -> None:
        with pytest.raises(ValueError):
            SingleChoiceQuiz(
                prompt="Q?",
                explanation="A.",
                options=[Option(id="a", text=""), make_option("b", "B"), make_option("c", "C")],
                correct_id="a",
            )


class TestMultipleChoiceQuizInvalid:
    def _make_base(self, **overrides: object) -> dict[str, object]:
        base: dict[str, object] = {
            "prompt": "Q?",
            "explanation": "A.",
            "options": [
                make_option("a", "A", "Why a is wrong"),
                make_option("b", "B", "Why b is wrong"),
                make_option("c", "C", "Why c is wrong"),
                make_option("d", "D", "Why d is wrong"),
            ],
        }
        base.update(overrides)
        return base

    @pytest.mark.parametrize(
        "case",
        [
            ("only_one_correct", {"correct_ids": ["a"]}),
            ("all_options_correct", {"correct_ids": ["a", "b", "c", "d"], "match": "all options correct"}),
            (
                "duplicate_correct_ids",
                {
                    "correct_ids": ["a", "a"],
                    "match": "unique",
                    "options": [
                        make_option("a", "A"),
                        make_option("b", "B", "Why B is wrong answer because not correct"),
                        make_option("c", "C", "Why C is wrong answer because not correct"),
                        make_option("d", "D", "Why D is wrong answer because not correct"),
                    ],
                },
            ),
            (
                "too_few_options",
                {
                    "options": [
                        make_option("a", "A", "Why a"),
                        make_option("b", "B", "Why b"),
                        make_option("c", "C", "Why c"),
                    ],
                    "correct_ids": ["a", "b"],
                },
            ),
        ],
    )
    def test_invalid(self, case: tuple[str, dict[str, object]]) -> None:
        _name, kwargs = case[0], case[1]
        match = kwargs.pop("match", None)
        if match is not None:
            match = str(match)
        with pytest.raises(ValueError, match=match):
            MultipleChoiceQuiz(**self._make_base(**kwargs))


class TestOrderingQuizInvalid:
    def _make_base(self, **overrides: object) -> dict[str, object]:
        base: dict[str, object] = {"prompt": "Order items.", "explanation": "A.", "common_mistakes": ["a-b-c"]}
        base.update(overrides)
        return base

    @pytest.mark.parametrize(
        "case",
        [
            (
                "not_permutation",
                {
                    "items": [make_option("a", "A"), make_option("b", "B"), make_option("c", "C")],
                    "correct_order": ["a", "b"],
                    "match": "permutation",
                },
            ),
            ("too_few_items", {"items": [make_option("a", "A"), make_option("b", "B")], "correct_order": ["a", "b"]}),
            (
                "too_many_items",
                {
                    "items": [{"id": chr(ord("a") + i), "text": chr(ord("A") + i)} for i in range(8)],
                    "correct_order": [chr(ord("a") + i) for i in range(8)],
                },
            ),
            (
                "duplicate_item_ids",
                {
                    "items": [make_option("a", "A"), make_option("a", "A dup"), make_option("c", "C")],
                    "correct_order": ["a", "a", "c"],
                    "match": "unique",
                },
            ),
            ("empty_prompt", {"prompt": ""}),
        ],
    )
    def test_invalid(self, case: tuple[str, dict[str, object]]) -> None:
        _name, kwargs = case[0], case[1]
        match = kwargs.pop("match", None)
        if match is not None:
            match = str(match)
        with pytest.raises(ValueError, match=match):
            OrderingQuiz(**self._make_base(**kwargs))


class TestNumericQuizInvalid:
    def _make_base(self, **overrides: object) -> dict[str, object]:
        base: dict[str, object] = {
            "prompt": "Q?",
            "explanation": "A.",
            "given": [],
            "steps": [make_step("x", "1", "Add one")],
            "answer": 1.0,
            "tolerance": 0.01,
            "common_mistakes": ["x = 2"],
        }
        base.update(overrides)
        return base

    @pytest.mark.parametrize(
        "case",
        [
            ("tolerance_too_high", {"tolerance": 0.2, "match": "tolerance"}),
            ("tolerance_zero", {"tolerance": 0.0, "match": "tolerance"}),
            (
                "given_name_uppercase",
                {
                    "given": [{"name": "Value", "value": 1.0}],
                    "steps": [make_step("result", "Value", "Add one")],
                    "match": "name",
                },
            ),
            (
                "step_shadows_given",
                {"given": [make_given("r", 3.0)], "steps": [make_step("r", "r * 2", "Multiply")], "match": "shadow"},
            ),
            ("step_name_hyphen", {"steps": [{"name": "my-value", "expr": "1", "comment": "Add one"}], "match": "name"}),
            (
                "duplicate_given_names",
                {
                    "given": [make_given("r", 3.0), make_given("r", 5.0)],
                    "steps": [make_step("result", "r * 2", "Multiply")],
                    "match": "given names must be unique",
                },
            ),
            (
                "duplicate_step_names",
                {
                    "steps": [make_step("result", "1", "First"), make_step("result", "2", "Second")],
                    "match": "step names must be unique",
                },
            ),
            ("non_finite_answer", {"answer": float("inf")}),
            ("nan_answer", {"answer": float("nan")}),
            ("empty_expr", {"steps": [{"name": "result", "expr": "", "comment": "Add one"}]}),
            ("empty_comment", {"steps": [{"name": "result", "expr": "1", "comment": ""}]}),
            ("non_finite_tolerance", {"tolerance": float("inf")}),
            ("given_non_finite_value", {"given": [{"name": "x", "value": float("inf")}], "match": "value"}),
            ("given_nan_value", {"given": [{"name": "x", "value": float("nan")}], "match": "value"}),
        ],
    )
    def test_invalid(self, case: tuple[str, dict[str, object]]) -> None:
        _name, kwargs = case[0], case[1]
        match = kwargs.pop("match", None)
        if match is not None:
            match = str(match)
        with pytest.raises(ValueError, match=match):
            NumericQuiz(**self._make_base(**kwargs))


class TestOptionIdRange:
    def test_ordering_valid_id_g(self) -> None:
        quiz = OrderingQuiz(
            prompt="Order items.",
            explanation="A.",
            items=[make_option(chr(ord("a") + i), chr(ord("A") + i)) for i in range(7)],
            correct_order=[chr(ord("a") + i) for i in range(7)],
            common_mistakes=["a-b-c-d-e-f-g"],
        )
        assert len(quiz.items) == 7


class TestExtraForbidden:
    @pytest.mark.parametrize(
        "model,kwargs",
        [
            (
                SingleChoiceQuiz,
                {
                    "prompt": "Q?",
                    "explanation": "A.",
                    "options": [make_option("a", "A"), make_option("b", "B"), make_option("c", "C")],
                    "correct_id": "a",
                    "extra_field": "x",
                },
            ),
            (Option, {"id": "a", "text": "A", "extra_field": "x"}),
            (Given, {"name": "x", "value": 1.0, "extra_field": "x"}),
            (Step, {"name": "x", "expr": "1", "comment": "c", "extra_field": "x"}),
        ],
    )
    def test_rejects_extra_fields(self, model: type[BaseModel], kwargs: dict[str, object]) -> None:
        with pytest.raises(ValueError, match="extra"):
            model(**kwargs)
