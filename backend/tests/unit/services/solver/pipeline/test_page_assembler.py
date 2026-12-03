"""Unit tests for PageAssembler (story 2.7.2)."""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from src.app.contracts.pipeline import (
    CONTENT_SCHEMA_VERSION,
    PageContent,
    QuizOutcome,
    SourceRange,
    WidgetFallback,
    WidgetOutcome,
)
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.solver.main_pass import (
    MainPassDirective,
    MainPassDraft,
    MainPassResult,
)
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from tests.support.fixtures.pipeline import json_mapping as _mapping

pytestmark = pytest.mark.unit


class TestPageAssembler:
    def test_assembles_complete_content(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        assert isinstance(content, PageContent)
        assert content.schema_version == CONTENT_SCHEMA_VERSION
        assert content.title == sample_context.title
        assert "From neurons to layers" in content.markdown
        assert '::quiz{ref="q1"}' in content.markdown
        assert '::quiz{ref="q2"}' in content.markdown
        assert "w1" in content.widgets
        assert _mapping(content.widgets["w1"])["status"] == "ready"
        assert _mapping(content.widgets["w1"])["primitive_id"] == "graph"
        assert _mapping(content.widgets["w1"])["mode"] == "watch"
        assert len(content.quizzes) == 2
        assert content.quizzes[0]["ref"] == "q1"
        assert content.quizzes[1]["ref"] == "q2"
        assert "key" in content.quizzes[0]
        assert len(content.answer_keys) == 2
        assert content.sources["w1"] == SourceRange(start=10, end=30)
        assert content.sources["q1"] == SourceRange(start=50, end=80)
        assert len(content.sections) == 3  # ## From neurons, ### Activation, ## Layers
        assert content.sections[0].title == "From neurons to layers"
        assert content.sections[0].anchor == "from-neurons-to-layers"
        assert content.sections[0].topic_id == "topic-neurons"
        assert content.sections[0].source_span is not None
        assert content.sections[0].page == 1

    def test_dropped_quiz_removed_from_markdown_and_quizzes(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        # Make q2 dropped
        dropped_quizzes = {**sample_quizzes, "q2": QuizOutcome.dropped(directive_ref="q2")}
        content = assembler.assemble(sample_context, sample_result, sample_widgets, dropped_quizzes)

        assert '::quiz{ref="q2"}' not in content.markdown
        assert '::quiz{ref="q1"}' in content.markdown
        assert len(content.quizzes) == 1
        assert content.quizzes[0]["ref"] == "q1"
        assert len(content.answer_keys) == 1

    def test_quiz_keys_stable_across_reassembly(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content1 = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)
        content2 = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        assert content1.quizzes[0]["key"] == content2.quizzes[0]["key"]
        assert content1.quizzes[1]["key"] == content2.quizzes[1]["key"]
        assert content1.answer_keys.keys() == content2.answer_keys.keys()

    def test_quiz_order_follows_markdown(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        assert content.quizzes[0]["ref"] == "q1"
        assert content.quizzes[1]["ref"] == "q2"

    def test_widget_slots_have_title(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        assert _mapping(content.widgets["w1"])["title"] == "Neuron Computation"

    def test_pending_widget_has_fallback(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        widgets = {
            "w1": WidgetOutcome(
                directive=MainPassDirective(ref="w1", kind="widget", intent="Show neuron", source_span="neuron"),
                status="pending",
                title="Neuron",
                fallback=WidgetFallback(kind="image", image_id="img_1"),
            )
        }
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, widgets, sample_quizzes)

        assert _mapping(content.widgets["w1"])["status"] == "pending"
        assert _mapping(_mapping(content.widgets["w1"])["fallback"])["type"] == "image"
        assert _mapping(_mapping(content.widgets["w1"])["fallback"])["image_id"] == "img_1"

    def test_fallback_widget_has_text_fallback(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        widgets = {
            "w1": WidgetOutcome(
                directive=MainPassDirective(ref="w1", kind="widget", intent="Show neuron", source_span="neuron"),
                status="fallback",
                title="Neuron",
                fallback=WidgetFallback(kind="text", text="Fallback text"),
            )
        }
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, widgets, sample_quizzes)

        assert _mapping(content.widgets["w1"])["status"] == "fallback"
        assert _mapping(_mapping(content.widgets["w1"])["fallback"])["type"] == "text"
        assert _mapping(_mapping(content.widgets["w1"])["fallback"])["text"] == "Fallback text"

    def test_code_widget_has_labels_not_primitive(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        widget_id = uuid4()
        widgets = {
            "w1": WidgetOutcome(
                directive=MainPassDirective(ref="w1", kind="widget", intent="Interactive", source_span="interactive"),
                status="ready",
                title="Interactive Demo",
                kind="code",
                widget_id=widget_id,
                labels={"run": "Run", "reset": "Reset"},
            )
        }
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, widgets, sample_quizzes)

        assert _mapping(content.widgets["w1"])["kind"] == "code"
        assert "labels" in _mapping(content.widgets["w1"])
        assert "primitive_id" not in _mapping(content.widgets["w1"])

    def test_images_from_directives_with_alias_mapping(
        self,
        sample_context: PartContext,
        sample_draft: MainPassDraft,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        from src.app.contracts.solver.main_pass import DirectiveSpan, PartImage

        img_uuid = UUID("11111111-1111-1111-1111-111111111111")
        draft_with_image = replace(
            sample_draft,
            directives=(
                *sample_draft.directives,
                MainPassDirective(
                    ref="img_1",
                    kind="image",
                    intent="Diagram",
                    source_span="diagram",
                    image_id="img_1",
                ),
            ),
        )
        result_with_image = MainPassResult(
            draft=draft_with_image,
            spans=(
                *sample_result.spans,
                DirectiveSpan(ref="img_1", kind="image", start=200, end=220),
            ),
            image_ids={"img_1": img_uuid},
        )
        # Add image to context
        context_with_image = replace(
            sample_context,
            images=(PartImage(id=img_uuid, alias="img_1", caption="A neuron diagram", description="desc"),),
        )
        assembler = PageAssembler()
        content = assembler.assemble(context_with_image, result_with_image, sample_widgets, sample_quizzes)

        assert "img_1" in content.images
        assert _mapping(content.images["img_1"])["image_id"] == str(img_uuid)
        assert _mapping(content.images["img_1"])["caption"] == "A neuron diagram"

    def test_public_quiz_fields_only(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        # Public quiz should not have answer fields
        for quiz in content.quizzes:
            assert "correct_id" not in quiz
            assert "correct_ids" not in quiz
            assert "correct_order" not in quiz
            assert "answer" not in quiz
            assert "explanation" not in quiz
            assert "why_wrong" not in quiz
            assert "common_mistakes" not in quiz
            # Should have public fields
            assert "key" in quiz
            assert "ref" in quiz
            assert "type" in quiz
            assert "prompt" in quiz

    def test_answer_keys_has_private_fields(
        self,
        sample_context: PartContext,
        sample_result: MainPassResult,
        sample_widgets: dict[str, WidgetOutcome],
        sample_quizzes: dict[str, QuizOutcome],
    ) -> None:
        assembler = PageAssembler()
        content = assembler.assemble(sample_context, sample_result, sample_widgets, sample_quizzes)

        for key, answer in content.answer_keys.items():
            assert key in [q["key"] for q in content.quizzes]
            answer_fields = _mapping(answer)
            # Check single_choice
            if "correct_id" in answer_fields:
                assert "explanation" in answer_fields
                assert "why_wrong" in answer_fields
            # Check numeric
            if "answer" in answer_fields:
                assert "tolerance" in answer_fields
                assert "explanation" in answer_fields
