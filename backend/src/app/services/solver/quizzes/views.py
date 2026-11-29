"""View functions for quiz responses: public_view exposes to clients, answer_view contains keys."""

from typing import Any

from src.app.services.solver.quizzes.schemas import (
    MultipleChoiceQuiz,
    NumericQuiz,
    OrderingQuiz,
    SingleChoiceQuiz,
)


def public_view(quiz: SingleChoiceQuiz | MultipleChoiceQuiz | OrderingQuiz | NumericQuiz) -> dict[str, Any]:
    """Return public fields of a quiz: type, prompt, and options/items/unit.

    Excludes: correct_id, correct_ids, correct_order, answer, steps, given,
    explanation, why_wrong, common_mistakes.
    """
    match quiz:
        case SingleChoiceQuiz():
            return {
                "type": "single_choice",
                "prompt": quiz.prompt,
                "options": [{"id": o.id, "text": o.text} for o in quiz.options],
            }
        case MultipleChoiceQuiz():
            return {
                "type": "multiple_choice",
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


def answer_view(quiz: SingleChoiceQuiz | MultipleChoiceQuiz | OrderingQuiz | NumericQuiz) -> dict[str, Any]:
    """Return the answer key for a quiz: correct answer, explanation, and why_wrong/common_mistakes.

    Does NOT include: type, prompt, options/items/unit.
    Returns JSON-compatible dict/list.
    """
    match quiz:
        case SingleChoiceQuiz():
            why_wrong_dict: dict[str, str] = {}
            for option in quiz.options:
                if option.id != quiz.correct_id and option.why_wrong is not None:
                    why_wrong_dict[option.id] = option.why_wrong
            return {
                "correct_id": quiz.correct_id,
                "explanation": quiz.explanation,
                "why_wrong": why_wrong_dict,
            }
        case MultipleChoiceQuiz():
            why_wrong: dict[str, str] = {}
            for option in quiz.options:
                if option.id not in quiz.correct_ids and option.why_wrong is not None:
                    why_wrong[option.id] = option.why_wrong
            return {
                "correct_ids": quiz.correct_ids,
                "explanation": quiz.explanation,
                "why_wrong": why_wrong,
            }
        case OrderingQuiz():
            return {
                "correct_order": quiz.correct_order,
                "explanation": quiz.explanation,
                "common_mistakes": quiz.common_mistakes,
            }
        case NumericQuiz():
            steps_data = [{"name": step.name, "expr": step.expr, "comment": step.comment} for step in quiz.steps]
            given_data = [{"name": g.name, "value": g.value, "unit": g.unit} for g in quiz.given]
            return {
                "answer": quiz.answer,
                "tolerance": quiz.tolerance,
                "given": given_data,
                "steps": steps_data,
                "explanation": quiz.explanation,
                "common_mistakes": quiz.common_mistakes,
            }
