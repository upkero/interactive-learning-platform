"""View functions for quiz responses: public_view exposes to clients, answer_view contains keys."""

from collections.abc import Collection
from typing import Literal, TypedDict

from src.app.services.solver.quizzes.schemas import (
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    Quiz,
    SingleChoiceQuiz,
)


class _PublicItem(TypedDict):
    id: str
    text: str


class _PublicChoice(TypedDict):
    type: Literal["single_choice", "multiple_choice"]
    prompt: str
    options: list[_PublicItem]


class _PublicOrdering(TypedDict):
    type: Literal["ordering"]
    prompt: str
    items: list[_PublicItem]


class _PublicNumeric(TypedDict):
    type: Literal["numeric"]
    prompt: str
    unit: str


class _SingleChoiceAnswer(TypedDict):
    correct_id: str
    explanation: str
    why_wrong: dict[str, str]


class _MultipleChoiceAnswer(TypedDict):
    correct_ids: list[str]
    explanation: str
    why_wrong: dict[str, str]


class _OrderingAnswer(TypedDict):
    correct_order: list[str]
    explanation: str
    common_mistakes: list[str]


class _Given(TypedDict):
    name: str
    value: float
    unit: str


class _Step(TypedDict):
    name: str
    expr: str
    comment: str


class _NumericAnswer(TypedDict):
    answer: float
    tolerance: float
    given: list[_Given]
    steps: list[_Step]
    explanation: str
    common_mistakes: list[str]


def public_view(quiz: Quiz) -> _PublicChoice | _PublicOrdering | _PublicNumeric:
    """Return public fields of a quiz: type, prompt, and options/items/unit.

    Excludes: correct_id, correct_ids, correct_order, answer, steps, given,
    explanation, why_wrong, common_mistakes.
    """
    match quiz:
        case SingleChoiceQuiz() | MultipleChoiceQuiz():
            return {
                "type": quiz.type,
                "prompt": quiz.prompt,
                "options": [{"id": o.id, "text": o.text} for o in quiz.options],
            }
        case OrderingQuiz():
            return {
                "type": "ordering",
                "prompt": quiz.prompt,
                "items": [{"id": o.id, "text": o.text} for o in quiz.items],
            }
        case NumericQuiz():
            return {
                "type": "numeric",
                "prompt": quiz.prompt,
                "unit": quiz.unit,
            }


def answer_view(quiz: Quiz) -> _SingleChoiceAnswer | _MultipleChoiceAnswer | _OrderingAnswer | _NumericAnswer:
    """Return the answer key for a quiz: correct answer, explanation, and why_wrong/common_mistakes.

    Does NOT include: type, prompt, options/items/unit.
    Returns JSON-compatible dict/list.
    """
    match quiz:
        case SingleChoiceQuiz():
            return {
                "correct_id": quiz.correct_id,
                "explanation": quiz.explanation,
                "why_wrong": _wrong_explanations(quiz.options, (quiz.correct_id,)),
            }
        case MultipleChoiceQuiz():
            return {
                "correct_ids": quiz.correct_ids,
                "explanation": quiz.explanation,
                "why_wrong": _wrong_explanations(quiz.options, quiz.correct_ids),
            }
        case OrderingQuiz():
            return {
                "correct_order": quiz.correct_order,
                "explanation": quiz.explanation,
                "common_mistakes": quiz.common_mistakes,
            }
        case NumericQuiz():
            return {
                "answer": quiz.answer,
                "tolerance": quiz.tolerance,
                "given": [{"name": g.name, "value": g.value, "unit": g.unit} for g in quiz.given],
                "steps": [{"name": step.name, "expr": step.expr, "comment": step.comment} for step in quiz.steps],
                "explanation": quiz.explanation,
                "common_mistakes": quiz.common_mistakes,
            }


def _wrong_explanations(options: list[Option], correct_ids: Collection[str]) -> dict[str, str]:
    return {
        option.id: option.why_wrong
        for option in options
        if option.id not in correct_ids and option.why_wrong is not None
    }
