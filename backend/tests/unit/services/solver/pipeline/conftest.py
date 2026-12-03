"""Shared fixtures of the tests of the part pipeline."""

from uuid import UUID, uuid4

import pytest

from src.app.contracts.documents.topic_node import TopicNode
from src.app.contracts.pipeline import QuizOutcome, WidgetOutcome
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.solver.main_pass import (
    DirectiveSpan,
    MainPassDirective,
    MainPassDraft,
    MainPassResult,
    ReaderProfile,
)


@pytest.fixture
def sample_context() -> PartContext:
    part_id = UUID("12345678-1234-5678-1234-567812345678")
    doc_id = UUID("87654321-4321-8765-4321-876543214321")
    topic = TopicNode(
        id="topic-neurons",
        title="From neurons to layers",
        level=1,
        start=0,
        end=200,
        own_tokens=100,
        total_tokens=200,
        page=1,
        children=(),
    )
    return PartContext(
        document_id=doc_id,
        part_id=part_id,
        part_index=0,
        part_number=1,
        title="From neurons to layers",
        locale="en",
        source_markdown="## From neurons to layers\n\nContent here.",
        reader_profile=ReaderProfile(level="novice", goal="understand", depth="standard"),
        document_title="Neural Networks",
        outline=(topic,),
        topics=(topic,),
        images=(),
    )


@pytest.fixture
def sample_draft() -> MainPassDraft:
    return MainPassDraft(
        markdown=(
            "## From neurons to layers\n\n"
            "A neuron computes a weighted sum.\n\n"
            '::widget{ref="w1"}\n\n'
            "### Activation functions\n\n"
            "ReLU is common.\n\n"
            '::quiz{ref="q1"}\n\n'
            "## Layers\n\n"
            "Stacking neurons.\n\n"
            '::quiz{ref="q2"}\n'
        ),
        directives=(
            MainPassDirective(ref="w1", kind="widget", intent="Show neuron computation", source_span="neuron computes"),
            MainPassDirective(ref="q1", kind="quiz", intent="Test activation knowledge", source_span="activation"),
            MainPassDirective(ref="q2", kind="quiz", intent="Test layer knowledge", source_span="layers"),
        ),
        key_terms=("neuron", "activation", "layer"),
    )


@pytest.fixture
def sample_result(sample_draft: MainPassDraft) -> MainPassResult:
    """Create a MainPassResult with spans and image_ids."""
    return MainPassResult(
        draft=sample_draft,
        spans=(
            DirectiveSpan(ref="w1", kind="widget", start=10, end=30),
            DirectiveSpan(ref="q1", kind="quiz", start=50, end=80),
            DirectiveSpan(ref="q2", kind="quiz", start=120, end=150),
        ),
        image_ids={},
    )


@pytest.fixture
def sample_widgets() -> dict[str, WidgetOutcome]:
    widget_id = uuid4()
    return {
        "w1": WidgetOutcome(
            directive=MainPassDirective(
                ref="w1",
                kind="widget",
                intent="Show neuron computation",
                source_span="neuron computes",
            ),
            status="ready",
            title="Neuron Computation",
            kind="config",
            widget_id=widget_id,
            primitive_id="graph",
            mode="watch",
            params={"nodes": [{"id": "n1"}]},
            labels={},
        )
    }


@pytest.fixture
def sample_quizzes() -> dict[str, QuizOutcome]:
    return {
        "q1": QuizOutcome.ready(
            directive_ref="q1",
            public={
                "type": "single_choice",
                "prompt": "What does a neuron apply after weighted sum?",
                "options": [{"id": "a", "text": "Activation"}, {"id": "b", "text": "Pooling"}],
            },
            answer={
                "correct_id": "a",
                "explanation": "Neurons apply activation functions.",
                "why_wrong": {"b": "Pooling is different."},
            },
        ),
        "q2": QuizOutcome.ready(
            directive_ref="q2",
            public={
                "type": "numeric",
                "prompt": "How many layers in a typical MLP?",
                "unit": "layers",
            },
            answer={
                "answer": 3.0,
                "tolerance": 1.0,
                "explanation": "Typically 2-4 layers.",
                "common_mistakes": ["1 layer is too shallow"],
            },
        ),
    }
