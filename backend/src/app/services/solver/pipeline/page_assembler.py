"""Page content assembly for the solver pipeline (story 2.7.2)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import JsonValue

from src.app.contracts.documents.topic_node import TopicNode
from src.app.contracts.pipeline import quiz_key
from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.page_content import (
    CONTENT_SCHEMA_VERSION,
    PageContent,
    PageSection,
    SourceRange,
)
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.solver.main_pass import MainPassResult

_HEADING = re.compile(r"^[ ]{0,3}(#{2,3})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_QUIZ_DIRECTIVE = re.compile(r"^[ ]{0,3}::quiz\{ref\s*=\s*(?:\"([^\"]+)\"|'([^']+)')[ \t]*\}[ \t]*$")
_DIRECTIVE = re.compile(
    r"^::(?:widget|quiz)\{ref\s*=\s*(?:\"([^\"]+)\"|'([^']+)')[ \t]*\}$"
    r"|^::image\{id\s*=\s*(?:\"([^\"]+)\"|'([^']+)')[ \t]*\}$"
)

_PUBLIC_FIELDS: dict[str, tuple[str, ...]] = {
    "single_choice": ("type", "prompt", "options"),
    "multiple_choice": ("type", "prompt", "options"),
    "ordering": ("type", "prompt", "items"),
    "numeric": ("type", "prompt", "unit"),
}
_ANSWER_FIELDS: dict[str, tuple[str, ...]] = {
    "single_choice": ("correct_id", "explanation", "why_wrong"),
    "multiple_choice": ("correct_ids", "explanation", "why_wrong"),
    "ordering": ("correct_order", "explanation", "common_mistakes"),
    "numeric": ("answer", "tolerance", "given", "steps", "explanation", "common_mistakes"),
}


@dataclass(frozen=True, slots=True)
class _Heading:
    level: int
    title: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class _Fence:
    marker: str
    length: int


def _fence_start(line: str) -> _Fence | None:
    match = _FENCE.match(line)
    if match is None:
        return None
    marker = match.group(1)
    return _Fence(marker=marker[0], length=len(marker))


def _fence_end(line: str, fence: _Fence) -> bool:
    match = _FENCE.match(line)
    if match is None:
        return False
    marker = match.group(1)
    if marker[0] != fence.marker or len(marker) < fence.length:
        return False
    return not line[match.end() :].strip()


def _iter_headings(markdown: str) -> list[_Heading]:
    """Extract level-2/3 headings outside fenced code blocks."""
    headings: list[_Heading] = []
    fence: _Fence | None = None
    offset = 0
    for line in markdown.splitlines(keepends=True):
        line_start = offset
        stripped = line.rstrip("\r\n")
        line_end = offset + len(stripped)  # end of heading text, not including newline
        if fence is not None:
            if _fence_end(stripped, fence):
                fence = None
        else:
            opened = _fence_start(stripped)
            if opened is not None:
                fence = opened
            else:
                match = _HEADING.match(stripped)
                if match is not None:
                    headings.append(
                        _Heading(
                            level=len(match.group(1)),
                            title=match.group(2).rstrip(),
                            start=line_start,
                            end=line_end,
                        )
                    )
        offset += len(line)
    return headings


class _Slugger:
    """Stateful GitHub-compatible heading slugger (matches github-slugger/rehype-slug)."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def slug(self, title: str) -> str:
        # Normalize: NFKC, lowercase
        normalized = unicodedata.normalize("NFKC", title).lower()
        # Keep only alphanumeric, space, hyphen, underscore
        kept: list[str] = []
        for char in normalized:
            category = unicodedata.category(char)
            if char == " " or char == "-" or char == "_" or category[0] in {"L", "N"}:
                kept.append(char)
        # Replace spaces with hyphens
        base = "".join(kept).replace(" ", "-")
        # Get current count and increment
        count = self._counts.get(base, 0)
        self._counts[base] = count + 1
        # First occurrence: no suffix; subsequent: -1, -2, ...
        return base if count == 0 else f"{base}-{count}"


def _walk_topics(topics: tuple[TopicNode, ...]) -> list[TopicNode]:
    result: list[TopicNode] = []
    for topic in topics:
        result.append(topic)
        result.extend(_walk_topics(topic.children))
    return result


def _normalized_title(title: str) -> str:
    normalized = unicodedata.normalize("NFKC", title).casefold()
    return " ".join(normalized.split())


def _directive_ref(line: str) -> str | None:
    match = _DIRECTIVE.match(line.strip())
    if match is None:
        return None
    return next((value for value in match.groups() if value is not None), None)


def _directive_positions(markdown: str) -> dict[str, int]:
    """Map directive refs to their positions in the rewritten Markdown."""
    positions: dict[str, int] = {}
    fence: _Fence | None = None
    offset = 0
    for line in markdown.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        if fence is not None:
            if _fence_end(stripped, fence):
                fence = None
        else:
            opened = _fence_start(stripped)
            if opened is not None:
                fence = opened
            else:
                ref = _directive_ref(stripped)
                if ref is not None:
                    positions.setdefault(ref, offset)
        offset += len(line)
    return positions


def _topic_for_source_offset(topics: list[TopicNode], offset: int) -> TopicNode | None:
    matches = [topic for topic in topics if topic.start <= offset < topic.end]
    if not matches:
        return None
    return min(matches, key=lambda topic: topic.end - topic.start)


def _build_sections(
    context: PartContext,
    markdown: str,
    result: MainPassResult,
) -> tuple[PageSection, ...]:
    """Build sections and link renamed headings to source topics."""
    headings = _iter_headings(markdown)
    topics = _walk_topics(context.topics)
    topics_by_title: dict[str, list[TopicNode]] = {}
    for t in topics:
        topics_by_title.setdefault(_normalized_title(t.title), []).append(t)

    directive_positions = _directive_positions(markdown)
    source_spans = {span.ref: span for span in result.spans if span.start is not None and span.end is not None}
    slugger = _Slugger()
    sections: list[PageSection] = []

    for index, heading in enumerate(headings):
        section_end = headings[index + 1].start if index + 1 < len(headings) else len(markdown)
        topic: TopicNode | None = None
        title_matches = topics_by_title.get(_normalized_title(heading.title), [])
        if title_matches:
            topic = title_matches[0]

        if topic is None:
            # Only fall back to directive spans if there are directives IN this section
            refs = [ref for ref, position in directive_positions.items() if heading.start <= position < section_end]
            for ref in refs:
                span = source_spans.get(ref)
                if span is None or span.start is None:
                    continue
                topic = _topic_for_source_offset(topics, span.start)
                if topic is not None:
                    break
            # If still no topic, leave as None (no fallback to first topic)

        sections.append(
            PageSection(
                title=heading.title,
                anchor=slugger.slug(heading.title),
                topic_id=topic.id if topic is not None else None,
                source_span=SourceRange(start=topic.start, end=topic.end) if topic is not None else None,
                page=topic.page if topic is not None else None,
            )
        )
    return tuple(sections)


def _remove_quiz_directives(markdown: str, dropped_refs: set[str]) -> str:
    """Remove standalone dropped quiz directives without changing other text."""
    if not dropped_refs:
        return markdown
    result: list[str] = []
    fence: _Fence | None = None
    for line in markdown.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        if fence is not None:
            if _fence_end(stripped, fence):
                fence = None
            result.append(line)
            continue

        opened = _fence_start(stripped)
        if opened is not None:
            fence = opened
            result.append(line)
            continue

        match = _QUIZ_DIRECTIVE.match(stripped)
        ref = next((value for value in match.groups() if value is not None), None) if match else None
        if ref is None or ref not in dropped_refs:
            result.append(line)
    return "".join(result)


def _select_fields(source: Mapping[str, JsonValue], fields: tuple[str, ...]) -> dict[str, JsonValue]:
    return {field: source[field] for field in fields if field in source}


def _public_quiz(outcome: QuizOutcome) -> dict[str, JsonValue]:
    quiz_type = str(outcome.public.get("type", ""))
    fields = _PUBLIC_FIELDS.get(quiz_type)
    if fields is None:
        raise ValueError(f"Unsupported quiz type: {quiz_type!r}")
    public = _select_fields(outcome.public, fields)
    if fields == ("type", "prompt", "unit"):
        public.setdefault("unit", "")
    return public


def _answer_quiz(outcome: QuizOutcome) -> dict[str, JsonValue]:
    quiz_type = str(outcome.public.get("type", ""))
    fields = _ANSWER_FIELDS.get(quiz_type)
    if fields is None:
        raise ValueError(f"Unsupported quiz type: {quiz_type!r}")
    return _select_fields(outcome.answer, fields)


class PageAssembler:
    """Assemble the stored page payload from a main-pass result and outcomes."""

    def assemble(
        self,
        context: PartContext,
        result: MainPassResult,
        widgets: Mapping[str, WidgetOutcome],
        quizzes: Mapping[str, QuizOutcome],
    ) -> PageContent:
        """Assemble the JSON content of one page.

        The quizzes keep the order of their directives in the Markdown and get
        the stable key ``sha1(part_id + index)[:12]``, where the index counts
        the original quiz directives (a dropped quiz does not shift the keys).
        A dropped quiz is removed from the Markdown and from the quizzes, a
        widget keeps its slot even when it fell back.
        """
        quiz_refs = [directive.ref for directive in result.draft.directives if directive.kind == "quiz"]
        public_quizzes: list[dict[str, JsonValue]] = []
        answer_keys: dict[str, JsonValue] = {}
        dropped_refs: set[str] = set()

        for index, ref in enumerate(quiz_refs):
            outcome = quizzes.get(ref)
            if outcome is None or outcome.status != "ready":
                dropped_refs.add(ref)
                continue
            # The pipeline passes the same key to story 2.6; fall back to the
            # stable derivation when a caller builds outcomes on its own.
            key = outcome.key or quiz_key(context.part_id, index)
            public_quizzes.append({"key": key, "ref": ref, **_public_quiz(outcome)})
            answer_keys[key] = _answer_quiz(outcome)

        final_markdown = _remove_quiz_directives(result.draft.markdown, dropped_refs)
        widget_slots = {ref: outcome.to_content() for ref, outcome in widgets.items()}
        images: dict[str, JsonValue] = {}
        captions = {image.id: image.caption for image in context.images}
        for directive in result.draft.directives:
            if directive.kind != "image" or directive.image_id is None:
                continue
            image_id = result.image_ids.get(directive.image_id)
            if image_id is not None:
                images[directive.image_id] = {
                    "image_id": str(image_id),
                    "caption": captions.get(image_id),
                }

        sources = {
            span.ref: SourceRange(start=span.start, end=span.end)
            for span in result.spans
            if span.start is not None and span.end is not None
        }
        return PageContent(
            schema_version=CONTENT_SCHEMA_VERSION,
            title=context.title,
            markdown=final_markdown,
            key_terms=result.draft.key_terms,
            widgets=widget_slots,
            images=images,
            quizzes=tuple(public_quizzes),
            answer_keys=answer_keys,
            sources=sources,
            sections=_build_sections(context, final_markdown, result),
        )


__all__ = ["PageAssembler", "quiz_key"]
