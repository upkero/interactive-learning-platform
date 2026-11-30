"""Keep the assembled section anchors in sync with the frontend heading IDs."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.solver.main_pass import MainPassResult
from src.app.services.solver.pipeline.page_assembler import PageAssembler

pytestmark = pytest.mark.unit

_FIXTURE = Path(__file__).resolve().parents[4] / "support" / "fixtures" / "main_pass" / "section_headings.json"
_CASES = json.loads(_FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("markdown", "sections"),
    [pytest.param(case["markdown"], case["sections"], id=case["name"]) for case in _CASES],
)
def test_assembled_headings_match_rehype_slug(
    markdown: str,
    sections: list[list[str]],
    sample_context: PartContext,
    sample_result: MainPassResult,
) -> None:
    draft = replace(sample_result.draft, markdown=markdown, directives=())
    result = replace(sample_result, draft=draft, spans=(), image_ids={})

    content = PageAssembler().assemble(sample_context, result, {}, {})

    assert content.markdown == markdown
    assert [[section.title, section.anchor] for section in content.sections] == sections
