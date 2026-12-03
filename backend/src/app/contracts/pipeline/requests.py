"""Requests submitted to the widget and quiz stages of the part pipeline."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID

from src.app.contracts.quizzes.quiz_generation import QuizGenerationContext
from src.app.contracts.solver.main_pass import MainPassDirective


@dataclass(frozen=True, slots=True)
class WidgetResolveRequest:
    """One widget directive submitted to the story 2.4 resolver.

    ``position`` is the index of the directive inside the part and is stored
    with the usage of the widget. ``image_ids`` maps the image aliases of the
    part to the real ``images.id`` values: the resolver needs them to decide
    whether the directive may fall back to the original picture.
    ``locale`` is the language of the replacement shown to the reader.
    """

    part_id: UUID
    directive: MainPassDirective
    position: int = 0
    image_ids: Mapping[str, UUID] = field(default_factory=dict)
    locale: str = "ru"


@dataclass(frozen=True, slots=True)
class QuizGenerationRequest:
    """One quiz directive submitted to the story 2.6 generator."""

    part_id: UUID
    directive: MainPassDirective
    quiz_key: str
    quiz_index: int
    context: QuizGenerationContext


__all__ = ["QuizGenerationRequest", "WidgetResolveRequest"]
