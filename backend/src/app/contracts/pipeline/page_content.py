"""Stored page-content contract produced by the solver pipeline."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import JsonValue

CONTENT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class SourceRange:
    """Offsets of a source quotation in the parsed document Markdown."""

    start: int
    end: int

    def to_content(self) -> dict[str, JsonValue]:
        return {"start": self.start, "end": self.end}


@dataclass(frozen=True, slots=True)
class PageSection:
    """One ``##``/``###`` heading and its link back to the source topic."""

    title: str
    anchor: str
    topic_id: str | None = None
    source_span: SourceRange | None = None
    page: int | None = None

    def to_content(self) -> dict[str, JsonValue]:
        return {
            "title": self.title,
            "anchor": self.anchor,
            "topic_id": self.topic_id,
            "source_span": self.source_span.to_content() if self.source_span is not None else None,
            "page": self.page,
        }


@dataclass(frozen=True, slots=True)
class PageContent:
    """Complete content stored in ``document_parts.content``.

    ``answer_keys`` is intentionally part of the stored payload. The public
    query service applies a strict allowlist before returning it to a client.
    """

    title: str
    markdown: str
    key_terms: tuple[str, ...] = ()
    widgets: Mapping[str, JsonValue] = field(default_factory=dict)
    images: Mapping[str, JsonValue] = field(default_factory=dict)
    quizzes: tuple[Mapping[str, JsonValue], ...] = ()
    answer_keys: Mapping[str, JsonValue] = field(default_factory=dict)
    sources: Mapping[str, SourceRange] = field(default_factory=dict)
    sections: tuple[PageSection, ...] = ()
    schema_version: int = CONTENT_SCHEMA_VERSION

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "schema_version": self.schema_version,
            "title": self.title,
            "markdown": self.markdown,
            "key_terms": list(self.key_terms),
            "widgets": dict(self.widgets),
            "images": dict(self.images),
            "quizzes": [dict(quiz) for quiz in self.quizzes],
            "answer_keys": dict(self.answer_keys),
            "sources": {ref: source.to_content() for ref, source in self.sources.items()},
            "sections": [section.to_content() for section in self.sections],
        }


__all__ = ["CONTENT_SCHEMA_VERSION", "PageContent", "PageSection", "SourceRange"]
