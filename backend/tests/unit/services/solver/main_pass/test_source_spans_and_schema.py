"""Tests for the main pass wire schema and source quotation offsets."""

import pytest
from pydantic import ValidationError

from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.ingest.splitting import Unit, to_plans
from src.app.services.solver.main_pass.directives import Directive, PageDraft
from src.app.services.solver.main_pass.prompts import MAIN_PASS_SYSTEM_PROMPT
from src.app.services.solver.main_pass.source_spans import locate_spans
from src.app.services.solver.quizzes.schemas import QUIZ_SCHEMAS

pytestmark = pytest.mark.unit


def directive(**updates: object) -> Directive:
    data: dict[str, object] = {
        "ref": "w1",
        "kind": "widget",
        "intent": "Explain the process",
        "source_span": "a quoted fragment",
    }
    data.update(updates)
    return Directive.model_validate(data)


def test_schema_keeps_inconsistent_draft_for_service_to_repair() -> None:
    draft = PageDraft(markdown="x" * 200, directives=[directive()], key_terms=["term"] * 5)
    assert draft.to_draft().directives[0].source_span == "a quoted fragment"


@pytest.mark.parametrize("ref", ["w0", "w100", "wabc", "widget"])
def test_ref_format(ref: str) -> None:
    with pytest.raises(ValidationError):
        directive(ref=ref)


def test_kind_specific_fields() -> None:
    image = directive(ref="img_1", kind="image", image_id="img_1")
    assert image.image_id == "img_1"
    assert directive(ref="q1", kind="quiz", params_hint="numeric").params_hint == "numeric"
    for updates in (
        {"ref": "img_1", "kind": "image", "image_id": "img_2"},
        {"ref": "img_1", "kind": "image", "image_id": "img_1", "params_hint": "data"},
        {"mode_hint": "dance"},
    ):
        with pytest.raises(ValidationError):
            directive(**updates)


def test_main_pass_instructs_the_model_to_choose_a_quiz_type() -> None:
    field_description = Directive.model_fields["params_hint"].description
    assert field_description is not None
    assert "set params_hint to exactly one" in MAIN_PASS_SYSTEM_PROMPT
    for quiz_type in QUIZ_SCHEMAS:
        assert quiz_type in MAIN_PASS_SYSTEM_PROMPT
        assert quiz_type in field_description
        assert directive(ref="q1", kind="quiz", params_hint=quiz_type).params_hint == quiz_type
    assert directive(ref="q1", kind="quiz").params_hint is None
    assert directive(params_hint="Mass: 2 kg").params_hint == "Mass: 2 kg"


def test_source_offsets_found_missing_and_whitespace() -> None:
    source = "Prefix: a quoted\n   fragment. suffix"
    found, missing = locate_spans(
        [directive(), directive(ref="w2", source_span="not in the source")],
        source,
        (PartSourceRange(0, 0, len(source)),),
    )
    assert found.start is not None and found.end is not None
    assert source[found.start : found.end] == "a quoted\n   fragment"
    assert missing.start is None and missing.end is None


def test_source_offsets_for_split_plan_fragments() -> None:
    prefix = "Заголовок пропущенной части\r\n"
    first = "\r\nThe first fragment ends here\r\n"
    skipped = "An unselected topic\r\n"
    last = "\r\nThe second fragment starts here. Ends here, then starts here.\r\n"
    source = prefix + first + skipped + last
    start = len(prefix)
    next_start = start + len(first) + len(skipped)
    # The adjacent units in the first fragment must form one quotable range.
    first_end = start + len(first)
    (plan,) = to_plans(
        [
            [
                Unit("a", "root", "First", start, start + 14, 2),
                Unit("a", "root", "First", start + 14, first_end, 2),
                Unit("c", "root", "Second", next_start, len(source), 6),
            ]
        ],
        source,
        lambda units: sum(unit.tokens for unit in units),
    )
    first_quote = directive(source_span="The first fragment ends here")
    last_quote = directive(ref="w2", source_span="The second fragment starts here")
    joined_quote = directive(ref="w3", source_span="ends here The second fragment")
    first_span, last_span, joined_span = locate_spans(
        [first_quote, last_quote, joined_quote], plan.markdown, plan.source_ranges
    )
    assert plan.markdown == f"{first.strip()}\n\n{last.strip()}"
    for quote, span in ((first_quote, first_span), (last_quote, last_span)):
        assert span.start == source.index(quote.source_span)
        assert source[span.start : span.end] == quote.source_span
    assert joined_span.start is None and joined_span.end is None

    (legacy_span,) = locate_spans([first_quote], plan.markdown, ())
    assert legacy_span.start is None and legacy_span.end is None
