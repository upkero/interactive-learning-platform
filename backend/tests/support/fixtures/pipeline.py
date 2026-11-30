"""Builders and port fakes for the part-processing pipeline tests (story 2.7)."""

import asyncio
from collections.abc import Mapping, Sequence
from uuid import UUID, uuid4

from pydantic import JsonValue

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.pipeline.outcomes import QuizOutcome, WidgetFallback, WidgetOutcome
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.pipeline.requests import QuizGenerationRequest, WidgetResolveRequest
from src.app.contracts.solver.main_pass import (
    DirectiveSpan,
    MainPassDirective,
    MainPassDraft,
    MainPassInput,
    MainPassResult,
    ReaderProfile,
)
from src.app.interfaces.services.pipeline_stages import (
    MainPassPort,
    PageAssemblerPort,
    PartContextLoaderPort,
    QuizGeneratorPort,
    WidgetResolverPort,
)
from tests.support.fakes.repositories.documents import FakeDocumentPartRepository


def json_mapping(value: JsonValue) -> Mapping[str, JsonValue]:
    """Narrow a stored JSON object so the assertions can index into it."""
    assert isinstance(value, dict)
    return value


def widget_directive(
    ref: str = "w1", *, intent: str = "Тройное рукопожатие", source_span: str = "SYN"
) -> MainPassDirective:
    return MainPassDirective(ref=ref, kind="widget", intent=intent, source_span=source_span)


def quiz_directive(ref: str = "q1", *, intent: str = "Что такое ACK?", source_span: str = "ACK") -> MainPassDirective:
    return MainPassDirective(ref=ref, kind="quiz", intent=intent, source_span=source_span)


def image_directive(ref: str = "img_1", *, image_id: str = "img_1") -> MainPassDirective:
    return MainPassDirective(ref=ref, kind="image", intent="Схема соединения", source_span="", image_id=image_id)


def ready_widget(directive: MainPassDirective, *, widget_id: UUID | None = None) -> WidgetOutcome:
    return WidgetOutcome.ready(
        directive=directive,
        title=directive.intent,
        kind="config",
        widget_id=widget_id or uuid4(),
        primitive_id="graph-messages",
        mode="steps",
        params={"nodes": [{"id": "client"}]},
    )


def pending_widget(directive: MainPassDirective) -> WidgetOutcome:
    return WidgetOutcome.pending(
        directive=directive,
        title=directive.intent,
        fallback=WidgetFallback(kind="text", text="Виджет не готов"),
    )


def build_context(
    *,
    part_id: UUID | None = None,
    document_id: UUID | None = None,
    locale: str = "ru",
    reader_profile: ReaderProfile | None = None,
) -> PartContext:
    return PartContext(
        document_id=document_id or uuid4(),
        part_id=part_id or uuid4(),
        part_index=0,
        part_number=1,
        title="Установление TCP-соединения",
        locale=locale,
        source_markdown="## Тройное рукопожатие\n\nSYN",
        reader_profile=reader_profile or ReaderProfile(level="intermediate", goal="understand", depth="standard"),
        document_title="Сети",
        outline=(),
        topics=(),
        images=(),
    )


def build_main_pass_result(
    directives: Sequence[MainPassDirective],
    *,
    markdown: str = '## Тройное рукопожатие\n\n::widget{ref="w1"}\n\n::quiz{ref="q1"}',
    key_terms: tuple[str, ...] = ("SYN", "ACK"),
) -> MainPassResult:
    return MainPassResult(
        draft=MainPassDraft(markdown=markdown, directives=tuple(directives), key_terms=key_terms),
        spans=tuple(DirectiveSpan(ref=item.ref, kind=item.kind, start=0, end=12) for item in directives),
        image_ids={},
    )


class FakeMainPass(MainPassPort):
    """Returns a prepared draft or fails like a broken model call."""

    def __init__(self, result: MainPassResult | None = None, *, error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.inputs: list[MainPassInput] = []

    async def run(self, payload: MainPassInput) -> MainPassResult:
        self.inputs.append(payload)
        if self.error is not None:
            raise self.error
        if self.result is None:
            raise AssertionError("main pass result is not configured")
        return self.result


class FakeWidgetResolver(WidgetResolverPort):
    """Resolves known directives; unknown refs and ``errors`` fail the call."""

    def __init__(
        self,
        outcomes: Mapping[str, WidgetOutcome] | None = None,
        *,
        errors: Sequence[str] = (),
        delays: Mapping[str, float] | None = None,
    ) -> None:
        self.outcomes = dict(outcomes or {})
        self.errors = set(errors)
        self.delays = dict(delays or {})
        self.requests: list[WidgetResolveRequest] = []
        self.active = 0
        self.max_active = 0

    async def resolve(self, request: WidgetResolveRequest) -> WidgetOutcome:
        self.requests.append(request)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            delay = self.delays.get(request.directive.ref, 0.0)
            if delay:
                await asyncio.sleep(delay)
            if request.directive.ref in self.errors:
                raise RuntimeError(f"resolver failed for {request.directive.ref}")
            return self.outcomes[request.directive.ref]
        finally:
            self.active -= 1


class FakeQuizGenerator(QuizGeneratorPort):
    """Returns prepared quiz outcomes; unknown refs and ``errors`` fail the call."""

    def __init__(
        self,
        outcomes: Mapping[str, QuizOutcome] | None = None,
        *,
        errors: Sequence[str] = (),
        delays: Mapping[str, float] | None = None,
    ) -> None:
        self.outcomes = dict(outcomes or {})
        self.errors = set(errors)
        self.delays = dict(delays or {})
        self.requests: list[QuizGenerationRequest] = []
        self.active = 0
        self.max_active = 0

    async def generate(self, request: QuizGenerationRequest) -> QuizOutcome:
        self.requests.append(request)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            delay = self.delays.get(request.directive.ref, 0.0)
            if delay:
                await asyncio.sleep(delay)
            if request.directive.ref in self.errors:
                raise RuntimeError(f"quiz generation failed for {request.directive.ref}")
            return self.outcomes[request.directive.ref]
        finally:
            self.active -= 1


class FakePageAssembler(PageAssemblerPort):
    """Stores the assembled content instead of building it."""

    def __init__(self, content: PageContent | None = None) -> None:
        self.content = content
        self.calls: list[
            tuple[PartContext, MainPassResult, Mapping[str, WidgetOutcome], Mapping[str, QuizOutcome]]
        ] = []

    def assemble(
        self,
        context: PartContext,
        result: MainPassResult,
        widgets: Mapping[str, WidgetOutcome],
        quizzes: Mapping[str, QuizOutcome],
    ) -> PageContent:
        self.calls.append((context, result, widgets, quizzes))
        if self.content is not None:
            return self.content
        return PageContent(title=context.title, markdown=result.draft.markdown, key_terms=result.draft.key_terms)


class FakeContextLoader(PartContextLoaderPort):
    """Returns a prepared context or fails like a missing part."""

    def __init__(self, context: PartContext | None = None, *, error: BaseException | None = None) -> None:
        self.context = context
        self.error = error
        self.requested: list[UUID] = []

    async def load(self, part_id: UUID) -> PartContext:
        self.requested.append(part_id)
        if self.error is not None:
            raise self.error
        if self.context is None:
            raise AssertionError("part context is not configured")
        return self.context


class RecordingPartRepository(FakeDocumentPartRepository):
    """Part repository that remembers every successful status transition."""

    def __init__(self) -> None:
        super().__init__()
        self.transitions: list[tuple[UUID, PartStatus]] = []

    async def transition(
        self,
        part_id: UUID,
        expected: frozenset[PartStatus],
        to: PartStatus,
        *,
        error: str | None = None,
        bump_attempts: bool = False,
        content: dict[str, JsonValue] | None = None,
    ) -> bool:
        changed = await super().transition(
            part_id,
            expected,
            to,
            error=error,
            bump_attempts=bump_attempts,
            content=content,
        )
        if changed:
            self.transitions.append((part_id, to))
        return changed


__all__ = [
    "FakeContextLoader",
    "FakeMainPass",
    "FakePageAssembler",
    "FakeQuizGenerator",
    "FakeWidgetResolver",
    "RecordingPartRepository",
    "build_context",
    "build_main_pass_result",
    "image_directive",
    "json_mapping",
    "pending_widget",
    "quiz_directive",
    "ready_widget",
    "widget_directive",
]
