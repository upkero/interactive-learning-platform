"""Typed outcomes exchanged by the part-processing stages."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Literal
from uuid import UUID

from pydantic import JsonValue

from src.app.contracts.solver.main_pass import MainPassDirective

WidgetStatus = Literal["ready", "pending", "fallback"]
WidgetKind = Literal["config", "code"]
FallbackKind = Literal["image", "text"]
QuizStatus = Literal["ready", "dropped"]


@dataclass(frozen=True, slots=True)
class WidgetFallback:
    """Replacement shown while a widget is unavailable."""

    kind: FallbackKind
    image_id: str | None = None
    text: str | None = None

    def to_content(self) -> dict[str, JsonValue]:
        if self.kind == "image":
            if not self.image_id:
                raise ValueError("Image fallback requires image_id")
            return {"type": "image", "image_id": self.image_id}
        if not self.text:
            raise ValueError("Text fallback requires text")
        return {"type": "text", "text": self.text}


@dataclass(frozen=True, slots=True)
class WidgetOutcome:
    """Result of resolving one widget directive."""

    directive: MainPassDirective
    status: WidgetStatus
    title: str
    kind: WidgetKind | None = None
    widget_id: UUID | None = None
    primitive_id: str | None = None
    mode: str | None = None
    params: Mapping[str, JsonValue] = field(default_factory=dict)
    labels: Mapping[str, str] = field(default_factory=dict)
    fallback: WidgetFallback | None = None

    def to_content(self) -> dict[str, JsonValue]:
        """Serialize the public slot shape consumed by ``GET /parts/{id}``."""
        if self.status == "ready":
            if self.kind is None or self.widget_id is None:
                raise ValueError("Ready widget requires kind and widget_id")
            content: dict[str, JsonValue] = {
                "status": "ready",
                "kind": self.kind,
                "widget_id": str(self.widget_id),
                "title": self.title,
            }
            if self.kind == "config":
                if not self.primitive_id or not self.mode:
                    raise ValueError("Config widget requires primitive_id and mode")
                content["primitive_id"] = self.primitive_id
                content["mode"] = self.mode
                content["params"] = dict(self.params)
            else:
                content["labels"] = dict(self.labels)
            return content
        if self.fallback is None:
            raise ValueError("Pending or fallback widget requires a replacement")
        return {"status": self.status, "title": self.title, "fallback": self.fallback.to_content()}

    def directive_payload(self) -> dict[str, JsonValue]:
        """Serialize the source directive for a later pending-widget retry."""
        return dict(asdict(self.directive))

    @classmethod
    def ready(
        cls,
        *,
        directive: MainPassDirective,
        title: str,
        kind: WidgetKind,
        widget_id: UUID,
        primitive_id: str | None = None,
        mode: str | None = None,
        params: Mapping[str, JsonValue] | None = None,
        labels: Mapping[str, str] | None = None,
    ) -> "WidgetOutcome":
        if kind == "config" and (primitive_id is None or mode is None):
            raise ValueError("Config widget requires primitive_id and mode")
        return cls(
            directive=directive,
            status="ready",
            title=title,
            kind=kind,
            widget_id=widget_id,
            primitive_id=primitive_id,
            mode=mode,
            params=params or {},
            labels=labels or {},
        )

    @classmethod
    def pending(
        cls,
        *,
        directive: MainPassDirective,
        title: str,
        fallback: WidgetFallback,
    ) -> "WidgetOutcome":
        return cls(
            directive=directive,
            status="pending",
            title=title,
            fallback=fallback,
        )

    @classmethod
    def fallback_widget(
        cls,
        *,
        directive: MainPassDirective,
        title: str,
        fallback: WidgetFallback,
    ) -> "WidgetOutcome":
        return cls(
            directive=directive,
            status="fallback",
            title=title,
            fallback=fallback,
        )


@dataclass(frozen=True, slots=True)
class QuizOutcome:
    """Public and private views of one generated quiz.

    ``key`` is the stable identifier of the quiz in ``content.quizzes`` and
    ``content.answer_keys``. The pipeline fills it with the value it passed to
    the generator, so the same key travels from story 2.6 to the page.
    """

    directive_ref: str
    status: QuizStatus
    key: str | None = None
    public: Mapping[str, JsonValue] = field(default_factory=dict)
    answer: Mapping[str, JsonValue] = field(default_factory=dict)

    def to_public(self) -> dict[str, JsonValue]:
        if self.status != "ready":
            raise ValueError("Quiz is not ready")
        return dict(self.public)

    def to_answer(self) -> dict[str, JsonValue]:
        if self.status != "ready":
            raise ValueError("Quiz is not ready")
        return dict(self.answer)

    @classmethod
    def ready(
        cls,
        *,
        directive_ref: str,
        public: Mapping[str, JsonValue],
        answer: Mapping[str, JsonValue],
        key: str | None = None,
    ) -> "QuizOutcome":
        return cls(
            directive_ref=directive_ref,
            status="ready",
            key=key,
            public=dict(public),
            answer=dict(answer),
        )

    @classmethod
    def dropped(cls, *, directive_ref: str, key: str | None = None) -> "QuizOutcome":
        return cls(
            directive_ref=directive_ref,
            status="dropped",
            key=key,
        )


__all__ = [
    "FallbackKind",
    "QuizOutcome",
    "QuizStatus",
    "WidgetFallback",
    "WidgetKind",
    "WidgetOutcome",
    "WidgetStatus",
]
