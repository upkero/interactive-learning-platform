"""Structured replies for the independent ordering solver."""

from src.app.services.solver.quizzes.quiz_verifier import OrderingSolverAnswer


def ordering_answer(order: list[str], *, ambiguous: bool = False) -> OrderingSolverAnswer:
    return OrderingSolverAnswer(
        order=order,
        adjacent_reasons=["The source establishes strict precedence."] * max(0, len(order) - 1),
        ambiguous=ambiguous,
        reasoning="Derived from the source.",
    )
