"""Quiz generation and answer key contracts."""

from src.app.services.solver.quizzes.quiz_generator import QuizGenerationResult, QuizGenerator
from src.app.services.solver.quizzes.quiz_verifier import QuizCheck, QuizVerifier, SolverAnswer
from src.app.services.solver.quizzes.schemas import (
    QUIZ_SCHEMAS,
    MultipleChoiceQuiz,
    NumericQuiz,
    Option,
    OrderingQuiz,
    Quiz,
    QuizAdapter,
    SingleChoiceQuiz,
)
from src.app.services.solver.quizzes.views import answer_view, public_view

__all__ = [
    "QUIZ_SCHEMAS",
    "MultipleChoiceQuiz",
    "NumericQuiz",
    "Option",
    "OrderingQuiz",
    "Quiz",
    "QuizAdapter",
    "QuizCheck",
    "QuizGenerationResult",
    "QuizGenerator",
    "QuizVerifier",
    "SingleChoiceQuiz",
    "SolverAnswer",
    "answer_view",
    "public_view",
]
