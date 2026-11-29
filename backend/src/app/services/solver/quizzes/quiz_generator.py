"""Quiz generation loop with independent verification (story 2.6.3).

The generator produces a quiz, the verifier checks it independently without
the answer key, and on mismatch there is exactly one repair turn before
the quiz is kept, rewritten, or dropped.
"""

from dataclasses import dataclass
from typing import cast

from src.app.contracts.quizzes.quiz_generation import (
    QuizGenerationContext,
    QuizGenerationOutcome,
)
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.llm.structured import call_structured
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.quizzes.prompts import build_generation_request, build_repair_request
from src.app.services.solver.quizzes.quiz_verifier import QuizVerifier
from src.app.services.solver.quizzes.schemas import (
    QUIZ_SCHEMAS,
    Quiz,
)


@dataclass(frozen=True, slots=True)
class QuizGenerationResult:
    """Result of one quiz generation with independent verification.

    Attributes:
        quiz: The generated quiz, or None if dropped.
        outcome: One of "kept", "rewritten", "dropped".
        reason: Human-readable reason for the outcome.
    """

    quiz: Quiz | None
    outcome: QuizGenerationOutcome
    reason: str


class QuizGenerator:
    """Generates quizzes and verifies them with an independent solver.

    The generation loop:
    1. Generate a quiz with main_llm (purpose="quiz_gen") using a single
       closed schema determined by the directive's params_hint.
    2. Verify with QuizVerifier (cheap_llm, purpose="quiz_verify").
       For numeric quizzes, steps are recomputed first.
    3. If verification matches -> outcome="kept".
    4. If mismatch -> exactly one repair turn: send the quiz, the solver's
       answer, and its reasoning back to main_llm for a corrected quiz.
    5. Re-verify the repaired quiz.
       - Match -> outcome="rewritten"
       - Mismatch/ambiguous/recompute_failed -> outcome="dropped"
    6. Record exactly one decision log entry per generate() call.

    Exceptions from LLM calls (LLMSchemaError, network errors, etc.) are
    NOT caught; they propagate to the caller (same style as MainPassService).
    """

    _VALID_TYPES = frozenset(("single_choice", "multiple_choice", "ordering", "numeric"))

    def __init__(
        self,
        *,
        llm: LLMClient,
        verifier: QuizVerifier,
        decision_log: DecisionLog,
    ) -> None:
        """Initialize the quiz generator.

        Args:
            llm: The main LLM client for quiz generation (purpose="quiz_gen").
            verifier: The QuizVerifier instance with its own cheap LLM client
                for independent solving (purpose="quiz_verify").
            decision_log: DecisionLog for recording quiz.check events and
                quiz.generated{type,outcome} metrics.
        """
        self._llm = llm
        self._verifier = verifier
        self._decision_log = decision_log

    async def generate(
        self,
        directive: MainPassDirective,
        context: QuizGenerationContext,
    ) -> QuizGenerationResult:
        """Generate and verify one quiz.

        Args:
            directive: The quiz directive from the main pass, containing
                intent, source_span, and params_hint for quiz type.
            context: Generation context with source_fragment, profile,
                quiz_key, and optional document/part IDs.

        Returns:
            QuizGenerationResult with the quiz (or None), outcome, and reason.

        Raises:
            LLMSchemaError: If the LLM returns invalid JSON for the schema.
            Other LLM exceptions: Network errors, rate limits, etc.
        """
        quiz_type = self._resolve_quiz_type(directive.params_hint)
        schema = QUIZ_SCHEMAS[quiz_type]

        # Step 1: Generate the quiz
        request = build_generation_request(directive, context, quiz_type)
        # QUIZ_SCHEMAS maps a type name to its concrete model class, so the
        # model answers with one closed schema; the cast only tells the type
        # checker that the value is one of the four quiz models.
        quiz = cast("Quiz", await call_structured(self._llm, request, schema))

        # Step 2: Verify
        check = await self._verifier.check(
            quiz,
            source_fragment=context.source_fragment,
            quiz_key=context.quiz_key,
        )

        if check.ok:
            outcome: QuizGenerationOutcome = "kept"
            reason = "matched"
            self._decision_log.quiz_check(
                quiz_key=context.quiz_key,
                quiz_type=quiz_type,
                outcome=outcome,
                reason=reason,
            )
            return QuizGenerationResult(quiz=quiz, outcome=outcome, reason=reason)

        # Step 3: One repair turn
        repair_request = build_repair_request(
            request,
            quiz,
            feedback=check.reason,
            solver_answer=check.solver,
        )
        repaired_quiz = cast("Quiz", await call_structured(self._llm, repair_request, schema))

        # Step 4: Re-verify
        check2 = await self._verifier.check(
            repaired_quiz,
            source_fragment=context.source_fragment,
            quiz_key=context.quiz_key,
        )

        if check2.ok:
            outcome = "rewritten"
            reason = "matched_after_repair"
            final_quiz = repaired_quiz
        else:
            outcome = "dropped"
            reason = check2.reason
            final_quiz = None

        self._decision_log.quiz_check(
            quiz_key=context.quiz_key,
            quiz_type=quiz_type,
            outcome=outcome,
            reason=reason,
        )
        return QuizGenerationResult(quiz=final_quiz, outcome=outcome, reason=reason)

    def _resolve_quiz_type(self, params_hint: str | None) -> str:
        """Resolve quiz type from directive params_hint.

        Args:
            params_hint: The hint from the directive, may be None or invalid.

        Returns:
            One of the four valid quiz types. Defaults to "single_choice"
            for None, empty, or unrecognized values (no exception raised).
        """
        if params_hint is not None:
            hint = params_hint.strip().lower()
            if hint in self._VALID_TYPES:
                return hint
        return "single_choice"


__all__ = ["QuizGenerationResult", "QuizGenerator"]
