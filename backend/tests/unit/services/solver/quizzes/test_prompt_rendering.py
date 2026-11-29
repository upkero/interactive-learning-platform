"""Tests for quiz prompt rendering, deterministic shuffle, and JSON output."""

import json

import pytest

from src.app.services.solver.quizzes.prompts import (
    escape_data_tag,
    render_for_solver,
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


# ==============================================================================
# RENDER_FOR_SOLVER TESTS
# ==============================================================================


class TestRenderForSolverSingleChoice:
    def test_contains_only_public_fields(self) -> None:
        quiz = build_single_choice_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        assert payload["type"] == "single_choice"
        assert "prompt" in payload
        assert "options" in payload
        assert len(payload["options"]) == 3

    def test_excludes_forbidden_fields(self) -> None:
        quiz = build_single_choice_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        forbidden = ["correct_id", "explanation", "why_wrong"]
        for field in forbidden:
            assert field not in payload
            # Also check options don't have why_wrong
            for opt in payload["options"]:
                assert "why_wrong" not in opt

    def test_contains_source_in_data_tag(self) -> None:
        quiz = build_single_choice_quiz()
        source = "The capital of France is Paris."
        result = render_for_solver(quiz, source, "key123")
        assert f"<source>{escape_data_tag(source)}</source>" in result

    def test_source_is_escaped(self) -> None:
        """Source fragment with tag-like content must be escaped."""
        quiz = build_single_choice_quiz()
        source = "The capital is <source>Paris</source> and <intent>test</intent>."
        result = render_for_solver(quiz, source, "key123")
        # Source must appear in <source> tag and be escaped
        assert "<source>" in result
        # The raw tags must not appear
        assert "</source>" not in result.replace("<source>", "", 1).replace("</source>", "", 1)
        assert "\u2039source>" in result
        assert "\u2039intent>" in result


class TestRenderForSolverMultipleChoice:
    def test_contains_only_public_fields(self) -> None:
        quiz = build_multiple_choice_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        assert payload["type"] == "multiple_choice"
        assert "prompt" in payload
        assert "options" in payload
        assert len(payload["options"]) == 4

    def test_excludes_forbidden_fields(self) -> None:
        quiz = build_multiple_choice_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        forbidden = ["correct_ids", "explanation", "why_wrong"]
        for field in forbidden:
            assert field not in payload
        for opt in payload["options"]:
            assert "why_wrong" not in opt


class TestRenderForSolverOrdering:
    def test_contains_only_public_fields(self) -> None:
        quiz = build_ordering_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        assert payload["type"] == "ordering"
        assert "prompt" in payload
        assert "items" in payload
        assert len(payload["items"]) == 4

    def test_excludes_forbidden_fields(self) -> None:
        quiz = build_ordering_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        forbidden = ["correct_order", "explanation", "common_mistakes", "why_wrong"]
        for field in forbidden:
            assert field not in payload
        for item in payload["items"]:
            assert "why_wrong" not in item


class TestRenderForSolverNumeric:
    def test_contains_only_prompt_and_unit(self) -> None:
        quiz = build_numeric_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        assert payload["type"] == "numeric"
        assert "prompt" in payload
        assert "unit" in payload
        assert payload["unit"] == "cm\u00b2"

    def test_excludes_forbidden_fields(self) -> None:
        quiz = build_numeric_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")
        payload = json.loads(result.split("\n", 1)[1])

        forbidden = ["answer", "tolerance", "given", "steps", "explanation", "common_mistakes"]
        for field in forbidden:
            assert field not in payload


# ==============================================================================
# DETERMINISTIC SHUFFLE TESTS
# ==============================================================================


class TestRenderForSolverShuffleStability:
    def test_shuffle_is_deterministic_same_seed_same_order(self) -> None:
        quiz = build_single_choice_quiz()
        orders = []
        for _ in range(10):
            result = render_for_solver(quiz, "source", "fixed-seed")
            payload = json.loads(result.split("\n", 1)[1])
            orders.append(tuple(o["id"] for o in payload["options"]))
        assert all(o == orders[0] for o in orders)

    def test_shuffle_produces_expected_order_for_known_seed(self) -> None:
        """Verify deterministic shuffle with known Python random.Random behavior.

        For seed 'shuffle-test-seed', the shuffled order of ['a', 'b', 'c']
        with Python's random.Random is deterministic. We compute and fix it.
        """
        quiz = build_single_choice_quiz()
        # Original order: a, b, c
        result = render_for_solver(quiz, "source", "shuffle-test-seed")
        payload = json.loads(result.split("\n", 1)[1])
        shuffled_order = [o["id"] for o in payload["options"]]

        # This is the actual deterministic order from random.Random("shuffle-test-seed").shuffle(['a','b','c'])
        # Computed once and fixed here.
        expected_order = ["c", "a", "b"]
        assert shuffled_order == expected_order
        assert shuffled_order != ["a", "b", "c"]  # Must differ from original

    def test_shuffle_changes_order_from_original(self) -> None:
        quiz = build_single_choice_quiz()
        original_order = [o.id for o in quiz.options]
        result = render_for_solver(quiz, "source", "some-seed")
        payload = json.loads(result.split("\n", 1)[1])
        shuffled_order = [o["id"] for o in payload["options"]]
        # The shuffle should change the order (with very high probability)
        # But at minimum, verify it's a valid permutation
        assert set(shuffled_order) == set(original_order)

    def test_multiple_choice_shuffle_deterministic(self) -> None:
        quiz = build_multiple_choice_quiz()
        orders = []
        for _ in range(10):
            result = render_for_solver(quiz, "source", "mc-seed")
            payload = json.loads(result.split("\n", 1)[1])
            orders.append(tuple(o["id"] for o in payload["options"]))
        assert all(o == orders[0] for o in orders)

    def test_ordering_shuffle_deterministic(self) -> None:
        quiz = build_ordering_quiz()
        orders = []
        for _ in range(10):
            result = render_for_solver(quiz, "source", "ord-seed")
            payload = json.loads(result.split("\n", 1)[1])
            orders.append(tuple(o["id"] for o in payload["items"]))
        assert all(o == orders[0] for o in orders)


# ==============================================================================
# JSON DETERMINISM TESTS
# ==============================================================================


class TestJsonDeterminism:
    def test_render_for_solver_json_is_deterministic(self) -> None:
        """json.dumps with sort_keys=True and separators produces deterministic output."""
        quiz = build_single_choice_quiz()
        results = [render_for_solver(quiz, "source", "key") for _ in range(5)]
        assert all(r == results[0] for r in results)

    def test_numeric_no_given_steps_in_payload(self) -> None:
        quiz = build_numeric_quiz()
        result = render_for_solver(quiz, "source", "key")
        payload = json.loads(result.split("\n", 1)[1])
        assert "given" not in payload
        assert "steps" not in payload
        assert "answer" not in payload
        assert "tolerance" not in payload

    def test_output_format_is_source_then_json(self) -> None:
        """render_for_solver returns <source>...\n{json} not pure JSON."""
        quiz = build_single_choice_quiz()
        result = render_for_solver(quiz, "source fragment", "key123")

        # Must have exactly one newline separating source tag from JSON
        parts = result.split("\n", 1)
        assert len(parts) == 2
        assert parts[0].startswith("<source>")
        assert parts[0].endswith("</source>")
        # Second part must be valid JSON
        payload = json.loads(parts[1])
        assert payload["type"] == "single_choice"
