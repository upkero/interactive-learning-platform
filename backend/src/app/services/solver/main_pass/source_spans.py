"""Find model-quoted source fragments without trusting model-computed offsets."""

import re
from collections.abc import Sequence

from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.contracts.solver.main_pass import DirectiveSpan, MainPassDirective
from src.app.services.solver.main_pass.directives import Directive


def locate_spans(
    directives: Sequence[Directive | MainPassDirective],
    part_markdown: str,
    source_ranges: Sequence[PartSourceRange],
) -> tuple[DirectiveSpan, ...]:
    """Locate quotes in real fragments and return their offsets into parsed.md."""
    spans: list[DirectiveSpan] = []
    for directive in directives:
        start, end = _locate_quote(directive.source_span, part_markdown, source_ranges)
        spans.append(
            DirectiveSpan(
                ref=directive.ref,
                kind=directive.kind,
                start=start,
                end=end,
            )
        )
    return tuple(spans)


def _locate_quote(
    quote: str, part_markdown: str, source_ranges: Sequence[PartSourceRange]
) -> tuple[int | None, int | None]:
    words = quote.split()
    if not words:
        return None, None
    pattern = re.compile(r"\s+".join(re.escape(word) for word in words))
    # Search each contiguous fragment so a synthetic join can never match.
    for part_start, start, end in source_ranges:
        match = pattern.search(part_markdown, part_start, part_start + end - start)
        if match is not None:
            return start + match.start() - part_start, start + match.end() - part_start
    return None, None
