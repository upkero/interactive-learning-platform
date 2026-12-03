"""Unit tests for the sections and the public view of the assembled page (story 2.7.2)."""

from dataclasses import replace

import pytest

from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.contracts.pipeline import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.page_content import SourceRange
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.solver.main_pass import (
    DirectiveSpan,
    MainPassDirective,
    MainPassDraft,
    MainPassResult,
)
from src.app.services.solver.main_pass.source_spans import locate_spans
from src.app.services.solver.pipeline.page_assembler import PageAssembler

pytestmark = pytest.mark.unit


class TestPageSections:
    """Tests of the sections of the page (2.7.2)."""

    def test_duplicate_pdf_titles_use_the_located_directive_span(
        self,
        sample_context: PartContext,
        sample_draft: MainPassDraft,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        page_one = "## Introduction\n\nStart with the activation function.\n\n"
        page_four = "## Computation\n\nA neuron computes a weighted sum.\n\n"
        page_seven = "## Introduction\n\nCombine the layers into a network.\n"
        source = page_one + page_four + page_seven
        first = replace(sample_context.topics[0], id="pdf-first", title="Introduction", end=len(page_one))
        other = replace(
            first, id="pdf-other", title="Computation", start=first.end, end=first.end + len(page_four), page=4
        )
        second = replace(first, id="pdf-second", start=other.end, end=len(source), page=7)
        topics = (first, other, second)
        context = replace(
            sample_context,
            source_markdown=source,
            outline=topics,
            topics=topics,
            source_ranges=(PartSourceRange(0, 0, len(source)),),
        )
        draft = replace(
            sample_draft,
            markdown=(
                '## Introduction\n\n::quiz{ref="q2"}\n\n'
                '## Introduction\n\n::quiz{ref="q1"}\n\n'
                '## Introduction\n\n::widget{ref="w1"}\n\n'
            ),
        )
        result = MainPassResult(
            draft=draft,
            spans=locate_spans(draft.directives, context.source_markdown, context.source_ranges),
            image_ids={},
        )

        content = PageAssembler().assemble(context, result, sample_widgets, sample_quizzes)

        layers_start = source.index("layers")
        assert content.sources["q2"] == SourceRange(layers_start, layers_start + len("layers"))
        section_links = [
            (section.anchor, section.topic_id, section.source_span, section.page) for section in content.sections
        ]
        assert section_links == [
            ("introduction", "pdf-second", SourceRange(second.start, second.end), 7),
            ("introduction-1", "pdf-first", SourceRange(first.start, first.end), 1),
            ("introduction-2", None, None, None),
        ]

    def test_sections_for_pdf_page(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        # Sections that match topics by title should have page number
        neurons_section = next(s for s in content.sections if s.title == "From neurons to layers")
        assert neurons_section.page == 1
        assert neurons_section.source_span is not None
        assert neurons_section.topic_id == "topic-neurons"

        # "Activation functions" doesn't match a topic by title, but contains quiz q1
        # whose span falls within topic-neurons (0-200), so fallback finds it
        activation_section = next(s for s in content.sections if s.title == "Activation functions")
        assert activation_section.page == 1
        assert activation_section.source_span is not None
        assert activation_section.topic_id == "topic-neurons"

        # "Layers" has quiz q2 whose span (120-150) falls within topic-neurons (0-200),
        # so fallback also finds the topic
        layers_section = next(s for s in content.sections if s.title == "Layers")
        assert layers_section.page == 1
        assert layers_section.source_span is not None
        assert layers_section.topic_id == "topic-neurons"

    def test_title_fallback_via_directive_span(
        self,
        sample_context: PartContext,
        sample_draft: MainPassDraft,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        """Test that section title fallback works via directive span when title doesn't match topic."""
        # Create a draft where heading title doesn't match topic title
        draft_mismatch = replace(
            sample_draft,
            markdown=('## Different Title\n\nA neuron computes a weighted sum.\n\n::widget{ref="w1"}\n\n'),
            directives=(
                MainPassDirective(
                    ref="w1",
                    kind="widget",
                    intent="Show neuron computation",
                    source_span="neuron computes",
                ),
            ),
        )
        result_mismatch = MainPassResult(
            draft=draft_mismatch,
            spans=(
                DirectiveSpan(ref="w1", kind="widget", start=50, end=70),  # Inside topic range 0-200
            ),
            image_ids={},
        )
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, result_mismatch, sample_widgets, {})

        # Should find topic via directive span fallback
        section = content.sections[0]
        assert section.title == "Different Title"
        assert section.topic_id == "topic-neurons"
        assert section.source_span is not None
        assert section.page == 1

    def test_renamed_pdf_sections_keep_links_from_dropped_and_retained_directives(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        first = replace(sample_context.topics[0], id="pdf-first", start=300, end=500, page=12)
        second = replace(first, id="pdf-second", title="Original second title", start=560, end=800, page=16)
        context = replace(sample_context, outline=(first, second), topics=(first, second))
        result = replace(
            sample_result,
            draft=replace(
                sample_result.draft,
                markdown='## New first title\r\n\r\n::quiz{ref="q1"}\r\n## New second title\r\n\r\n::quiz{ref="q2"}',
            ),
            spans=(
                DirectiveSpan(ref="q1", kind="quiz", start=320, end=360),
                DirectiveSpan(ref="q2", kind="quiz", start=620, end=650),
            ),
        )
        quizzes = {**sample_quizzes, "q1": QuizOutcome.dropped(directive_ref="q1")}

        content = PageAssembler().assemble(context, result, sample_widgets, quizzes)

        assert '::quiz{ref="q1"}' not in content.markdown
        assert '::quiz{ref="q2"}' in content.markdown
        assert [quiz["ref"] for quiz in content.quizzes] == ["q2"]
        section_links = [
            (section.title, section.topic_id, section.source_span, section.page) for section in content.sections
        ]
        assert section_links == [
            ("New first title", "pdf-first", SourceRange(300, 500), 12),
            ("New second title", "pdf-second", SourceRange(560, 800), 16),
        ]

    def test_dropped_quiz_standalone_directive_with_leading_spaces_removed(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
    ) -> None:
        """Test that standalone quiz directives with 0-3 leading spaces and trailing whitespace are removed."""
        # Create a draft with various standalone quiz directive formats
        draft_with_various_formats = replace(
            sample_result.draft,
            markdown=(
                "## Title\n\n"
                "Content before.\n\n"
                '::quiz{ref="q1"}\n\n'  # 0 leading spaces
                '  ::quiz{ref="q2"}  \n\n'  # 2 leading spaces, trailing whitespace
                "   ::quiz{ref='q3'}\t\n\n"  # 3 leading spaces, tab, trailing whitespace
                '    ::quiz{ref="q4"}\n\n'  # 4 leading spaces - should NOT be removed (not standalone)
                "Content after."
            ),
            directives=(
                MainPassDirective(ref="q1", kind="quiz", intent="Test 1", source_span="span1"),
                MainPassDirective(ref="q2", kind="quiz", intent="Test 2", source_span="span2"),
                MainPassDirective(ref="q3", kind="quiz", intent="Test 3", source_span="span3"),
                MainPassDirective(ref="q4", kind="quiz", intent="Test 4", source_span="span4"),
            ),
        )
        result_with_formats = replace(sample_result, draft=draft_with_various_formats)

        # Create quizzes for all four directives
        quizzes = {
            "q1": QuizOutcome.dropped(directive_ref="q1"),
            "q2": QuizOutcome.dropped(directive_ref="q2"),
            "q3": QuizOutcome.dropped(directive_ref="q3"),
            "q4": QuizOutcome.ready(
                directive_ref="q4",
                public={"type": "single_choice", "prompt": "Test 4", "options": []},
                answer={"correct_id": "a", "explanation": "Test"},
            ),
        }
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, result_with_formats, sample_widgets, quizzes)

        # q1, q2, q3 should be removed (standalone with 0-3 leading spaces)
        assert '::quiz{ref="q1"}' not in content.markdown
        assert '::quiz{ref="q2"}' not in content.markdown
        assert '::quiz{ref="q3"}' not in content.markdown
        # q4 should remain (4 leading spaces = not standalone)
        assert '::quiz{ref="q4"}' in content.markdown

        # Only q4 should be in quizzes
        assert len(content.quizzes) == 1
        assert content.quizzes[0]["ref"] == "q4"


class TestIntegrationWithPartQueryService:
    """Test that assembled content works with the public query service."""

    def test_answer_keys_not_in_public_fields(self) -> None:
        from src.app.services.documents.part_query_service import _PUBLIC_CONTENT_FIELDS

        assert "answer_keys" not in _PUBLIC_CONTENT_FIELDS

    def test_schema_matches_public_fields(self) -> None:
        from src.app.schemas.parts import PartContentOut
        from src.app.services.documents.part_query_service import _PUBLIC_CONTENT_FIELDS

        assert set(PartContentOut.model_fields.keys()) == _PUBLIC_CONTENT_FIELDS
