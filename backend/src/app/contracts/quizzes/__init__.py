"""Immutable contracts of quiz attempts and generation."""

from src.app.contracts.quizzes.quiz_attempt_record import QuizAttemptRecord
from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext, QuizGenerationOutcome

__all__ = ["QuizAttemptRecord", "QuizGenerationContext", "QuizGenerationOutcome"]
