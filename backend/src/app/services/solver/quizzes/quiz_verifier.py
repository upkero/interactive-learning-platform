"""Independent quiz verification without answer key (story 2.6.3).

The verifier solves a quiz using only the public representation and source
fragment, then compares its answer to the stored key. Numeric quizzes are
recomputed locally before any LLM call.
"""

import math
from dataclasses import dataclass
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StringConstraints, model_validator

from src.app.interfaces.llm.llm_client import LLMClient
from src.app.llm.structured import call_structured
from src.app.services.solver.quizzes.prompts import build_verifier_request
from src.app.services.solver.quizzes.safe_calc import UnsafeExpressionError, recompute
from src.app.services.solver.quizzes.schemas import (
    MultipleChoiceQuiz,
    NumericQuiz,
    OrderingQuiz,
    Quiz,
    SingleChoiceQuiz,
)


class SolverAnswer(BaseModel):
    """Independent solver answer in the format used for comparison and repair."""

    model_config = ConfigDict(extra="forbid")

    choice_ids: list[str] = Field(default_factory=list, description="For single/multiple choice")
    order: list[str] = Field(default_factory=list, description="For ordering")
    value: float | None = Field(default=None, description="For numeric", allow_inf_nan=False)
    ambiguous: bool = Field(description="True if the fragment does not allow an unambiguous answer")
    reasoning: str = Field(
        max_length=800,
        description="Explanation of how the answer was derived from the source",
    )


class NumericSolverAnswer(BaseModel):
    """Structured response required from the solver for numeric quizzes."""

    model_config = ConfigDict(extra="forbid")

    numeric_answer: StrictFloat | None = Field(
        description="The actual computed number in the exercise unit, only null when ambiguous",
        allow_inf_nan=False,
    )
    ambiguous: bool = Field(description="True if the source and exercise do not determine a unique answer")
    reasoning: str = Field(max_length=800, description="Brief explanation of the calculation")

    @model_validator(mode="after")
    def _check_answer(self) -> Self:
        if not self.ambiguous and self.numeric_answer is None:
            raise ValueError("numeric_answer must contain a number when ambiguous is false")
        return self


class OrderingSolverAnswer(BaseModel):
    """Independent ordering with one explanation for each strict adjacency."""

    model_config = ConfigDict(extra="forbid")

    order: list[str] = Field(max_length=7, description="Every item id in the unique order, empty if ambiguous")
    adjacent_reasons: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]] = (
        Field(max_length=6, description="Why each neighboring pair must be in this order, empty if ambiguous")
    )
    ambiguous: bool
    reasoning: str = Field(max_length=800)


@dataclass(frozen=True, slots=True)
class QuizCheck:
    """Result of quiz verification.

    Attributes:
        ok: Whether the solver's answer matches the key.
        reason: Human-readable reason ('matched', 'mismatch', 'ambiguous',
            'recompute_failed: ...', 'recompute_mismatch: ...').
        solver: The solver's answer when available (None for recompute failures).
    """

    ok: bool
    reason: str
    solver: SolverAnswer | None = None


class QuizVerifier:
    """Verifies quizzes by solving them independently without the answer key."""

    def __init__(self, *, llm: LLMClient) -> None:
        """Initialize the verifier with an LLM client.

        Args:
            llm: The LLM client to use for solving quizzes.
        """
        self._llm = llm

    async def check(
        self,
        quiz: Quiz,
        *,
        source_fragment: str,
        quiz_key: str,
    ) -> QuizCheck:
        """Verify a quiz by solving it independently.

        For numeric quizzes, first recomputes the answer from steps.
        If recomputation fails or mismatches, returns immediately without
        calling the LLM.

        Args:
            quiz: The quiz to verify.
            source_fragment: The source text the quiz is based on.
            quiz_key: Stable key used for deterministic option shuffling.

        Returns:
            QuizCheck with ok, reason, and the solver's answer (if any).
        """
        request = build_verifier_request(quiz, source_fragment, quiz_key)
        if isinstance(quiz, NumericQuiz):
            recompute_result = self._recompute_numeric(quiz)
            if recompute_result is not None:
                return recompute_result
            numeric = await call_structured(self._llm, request, NumericSolverAnswer)
            solved = SolverAnswer(
                value=numeric.numeric_answer, ambiguous=numeric.ambiguous, reasoning=numeric.reasoning
            )
        elif isinstance(quiz, OrderingQuiz):
            ordered = await call_structured(self._llm, request, OrderingSolverAnswer)
            solved = SolverAnswer(order=ordered.order, ambiguous=ordered.ambiguous, reasoning=ordered.reasoning)
            if not ordered.ambiguous and len(ordered.adjacent_reasons) != max(0, len(ordered.order) - 1):
                return QuizCheck(ok=False, reason="order_not_proven", solver=solved)
        else:
            solved = await call_structured(self._llm, request, SolverAnswer)

        # Ambiguous means the source doesn't contain enough information
        if solved.ambiguous:
            return QuizCheck(ok=False, reason="ambiguous", solver=solved)

        # Compare solver answer with key
        ok = self._matches(quiz, solved)
        return QuizCheck(ok=ok, reason="matched" if ok else "mismatch", solver=solved)

    def _recompute_numeric(self, quiz: NumericQuiz) -> QuizCheck | None:
        """Recompute numeric quiz answer from steps.

        Returns:
            QuizCheck if recompute fails or mismatches, None if successful.
        """
        try:
            computed = recompute(quiz)
        except (UnsafeExpressionError, ArithmeticError, ValueError) as exc:
            return QuizCheck(ok=False, reason=f"recompute_failed: {exc}")

        if not self._close(computed, quiz.answer, quiz.tolerance):
            return QuizCheck(
                ok=False,
                reason=f"recompute_mismatch: steps give {computed:g}, answer {quiz.answer:g}",
            )

        return None

    def _matches(self, quiz: Quiz, solved: SolverAnswer) -> bool:
        """Compare solver answer with the quiz key."""
        match quiz:
            case SingleChoiceQuiz():
                return solved.choice_ids == [quiz.correct_id]
            case MultipleChoiceQuiz():
                return (
                    len(solved.choice_ids) == len(quiz.correct_ids)
                    and len(set(solved.choice_ids)) == len(solved.choice_ids)
                    and set(solved.choice_ids) == set(quiz.correct_ids)
                )
            case OrderingQuiz():
                return solved.order == quiz.correct_order
            case NumericQuiz():
                return solved.value is not None and self._close(solved.value, quiz.answer, quiz.tolerance)
        return False

    @staticmethod
    def _close(a: float, b: float, rel: float) -> bool:
        """Compare two floats with relative and absolute tolerance."""
        return math.isclose(a, b, rel_tol=rel, abs_tol=1e-9)


__all__ = ["QuizCheck", "QuizVerifier", "SolverAnswer"]
