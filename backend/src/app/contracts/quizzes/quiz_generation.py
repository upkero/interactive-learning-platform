"""Input and outcome contracts for quiz generation (story 2.6)."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from src.app.contracts.solver.main_pass import ReaderProfile

QuizGenerationOutcome = Literal["kept", "rewritten", "dropped"]


@dataclass(frozen=True, slots=True)
class QuizGenerationContext:
    """Context needed to generate and independently verify one quiz.

    ``quiz_key`` is supplied by the caller. The page assembler owns key
    creation in story 2.7, while the verifier needs the same stable value
    to shuffle options deterministically.

    ``document_id`` and ``part_id`` are optional because the quiz service
    can be exercised without a persisted part; they are copied into LLM
    request metadata when present.
    """

    source_fragment: str
    profile: ReaderProfile
    quiz_key: str
    key_terms: tuple[str, ...] = ()
    document_id: UUID | None = None
    part_id: UUID | None = None


__all__ = ["QuizGenerationContext", "QuizGenerationOutcome"]
