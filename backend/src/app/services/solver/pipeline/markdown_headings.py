"""Extract Markdown headings and assign the IDs that rehype-slug will render."""

import re
from dataclasses import dataclass
from itertools import pairwise

from markdown_it.rules_inline import StateInline, autolink
from markdown_it.token import Token

from src.app.services.solver.main_pass.directive_parser import create_solver_markdown_parser
from src.app.services.solver.pipeline._github_slugger_regex import DISALLOWED_SLUG_CHARACTERS

_LINE_BREAK = re.compile(r"\r\n|\r|\n")


@dataclass(frozen=True, slots=True)
class SectionHeading:
    title: str
    rendered_text: str
    anchor: str
    start: int


class _Slugger:
    """Allocate anchors with github-slugger 2.0.0 collision semantics."""

    def __init__(self) -> None:
        self._occurrences: dict[str, int] = {}

    def slug(self, text: str) -> str:
        base = DISALLOWED_SLUG_CHARACTERS.sub("", text.lower()).replace(" ", "-")
        anchor = base
        while anchor in self._occurrences:
            self._occurrences[base] += 1
            anchor = f"{base}-{self._occurrences[base]}"
        self._occurrences[anchor] = 0
        return anchor


def _autolink_with_source_label(state: StateInline, silent: bool) -> bool:
    start = state.pos
    matched = autolink(state, silent)
    if matched and not silent:
        # The parser emits link_open, text, link_close. Remark keeps the
        # original label, including percent escapes and punycode domains.
        state.tokens[-2].content = state.src[start + 1 : state.pos - 1]
    return matched


_MARKDOWN = create_solver_markdown_parser()
_MARKDOWN.inline.ruler.at("autolink", _autolink_with_source_label)


def _heading_text(inline: Token) -> str:
    # Like hast-util-to-string, collect text from emphasis, links and code.
    # Image descriptions are attributes and raw HTML contributes no text nodes.
    parts: list[str] = []
    for token in inline.children or ():
        if token.type in {"text", "code_inline"}:
            parts.append(token.content)
        elif token.type in {"softbreak", "hardbreak"}:
            parts.append("\n")
    return "".join(parts)


def section_headings(markdown: str) -> list[SectionHeading]:
    """Read level-two and level-three headings from the published Markdown."""
    line_starts = [0, *(match.end() for match in _LINE_BREAK.finditer(markdown))]
    slugger = _Slugger()
    sections: list[SectionHeading] = []
    for heading, inline in pairwise(_MARKDOWN.parse(markdown)):
        if heading.type != "heading_open" or heading.map is None:
            continue
        rendered_text = _heading_text(inline)
        anchor = slugger.slug(rendered_text)
        # All rendered heading levels reserve IDs, including those missing from the TOC.
        if heading.tag in {"h2", "h3"}:
            sections.append(SectionHeading(inline.content, rendered_text, anchor, line_starts[heading.map[0]]))
    return sections
