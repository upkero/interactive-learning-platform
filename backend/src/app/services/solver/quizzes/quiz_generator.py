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
from src.app.exceptions.llm import LLMOutputTruncatedError, LLMSchemaError
from src.app.interfaces.llm.llm_client import LLMClient
from src.app.llm.structured import call_structured
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.quizzes.language import SourceLanguage, mismatched_language_fields, source_language
from src.app.services.solver.quizzes.prompts import PROMPT_VERSION, build_generation_request, build_repair_request
from src.app.services.solver.quizzes.quiz_verifier import QuizCheck, QuizVerifier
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
    6. Record exactly one decision for a completed quiz. Drop a quiz if its
       response remains invalid after a schema retry or if a model truncates
       its response. Other provider errors propagate to the caller.
    """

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
            LLMError: If the provider fails to complete the request.
        """
        quiz_type = self._resolve_quiz_type(directive.params_hint)
        try:
            result = await self._generate_and_verify(directive, context, quiz_type)
        except LLMSchemaError:
            # The exception can contain model output. Log only the stable reason.
            result = QuizGenerationResult(quiz=None, outcome="dropped", reason="invalid_model_response")
        except LLMOutputTruncatedError:
            result = QuizGenerationResult(quiz=None, outcome="dropped", reason="truncated_model_response")

        self._decision_log.quiz_check(
            quiz_key=context.quiz_key,
            quiz_type=quiz_type,
            outcome=result.outcome,
            reason=result.reason,
            prompt_version=PROMPT_VERSION,
            document_id=str(context.document_id) if context.document_id is not None else None,
            part_id=str(context.part_id) if context.part_id is not None else None,
        )
        return result

    async def _generate_and_verify(
        self,
        directive: MainPassDirective,
        context: QuizGenerationContext,
        quiz_type: str,
    ) -> QuizGenerationResult:
        schema = QUIZ_SCHEMAS[quiz_type]
        request = build_generation_request(directive, context, quiz_type)
        # QUIZ_SCHEMAS maps a type name to its concrete model class, so the
        # model answers with one closed schema; the cast only tells the type
        # checker that the value is one of the four quiz models.
        quiz = cast("Quiz", await call_structured(self._llm, request, schema))

        language = source_language(context.source_fragment)
        check, feedback = await self._check(quiz, context, language)
        if check.ok:
            return QuizGenerationResult(quiz=quiz, outcome="kept", reason="matched")

        repair_request = build_repair_request(
            request,
            quiz,
            feedback=feedback,
            solver_answer=check.solver,
        )
        repaired_quiz = cast("Quiz", await call_structured(self._llm, repair_request, schema))

        repaired_check, _ = await self._check(repaired_quiz, context, language)

        if repaired_check.ok:
            return QuizGenerationResult(quiz=repaired_quiz, outcome="rewritten", reason="matched_after_repair")
        return QuizGenerationResult(quiz=None, outcome="dropped", reason=repaired_check.reason)

    async def _check(
        self, quiz: Quiz, context: QuizGenerationContext, language: SourceLanguage | None
    ) -> tuple[QuizCheck, str]:
        if language is not None and (fields := mismatched_language_fields(quiz, language)):
            feedback = f"Rewrite these fields in the language of the source fragment: {', '.join(fields)}."
            return QuizCheck(ok=False, reason="source_language_mismatch"), feedback
        check = await self._verifier.check(quiz, source_fragment=context.source_fragment, quiz_key=context.quiz_key)
        return check, check.reason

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
            if hint in QUIZ_SCHEMAS:
                return hint
        return "single_choice"


__all__ = ["QuizGenerationResult", "QuizGenerator"]
