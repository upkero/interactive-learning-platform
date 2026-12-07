"""Integration of the resolver of story 2.4 with the generator of story 2.5.

The generator runs against a test double of the story 1.11 sandbox. The tests
cover the two branches that matter for the resolver: a widget the generator
accepts (it is saved and described) and a widget it does not accept (the
resolver falls back to the original picture or to the text).
"""

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.app.contracts.codegen.request import CodegenRequest
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveOutcome, ResolveRequest
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.solver.widget_candidate import WidgetCandidate
from src.app.contracts.widgets import WidgetDescriptionRecord
from src.app.contracts.widgets.statuses import UsageStatus
from src.app.contracts.widgets.widget_usage_record import WidgetUsageRecord
from src.app.exceptions.sandbox import SandboxUnavailableError
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.services.solver.codegen.code_generator import CodeGenerator
from src.app.services.solver.codegen.judge import Judge
from src.app.services.solver.codegen.schemas import CodegenResult, JudgeVerdict
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.degrading_resolver import DegradingResolver
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.llm_outputs import RerankVerdict, WidgetDescriptionDraft
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.resolver.resolver import Resolver
from src.app.services.solver.resolver.synthesis import (
    CodegenGenerator,
    CodegenSynthesizer,
    build_codegen_request,
    params_hint_json,
)
from src.app.services.solver.search.widget_search import WidgetSearch
from tests.support.fakes.codegen import (
    FakeJudge,
    create_decision_log,
    create_sample_catalog,
    create_settings,
    create_valid_widget,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.fakes.sandbox.sandbox import FakeSandbox
from tests.support.time import now

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class RecordingLibrary(WidgetLibrary):
    """Stub of the widget library that records what the synthesis saves."""

    def __init__(self, widget_id: UUID | None = None) -> None:
        self.widget_id = widget_id or uuid4()
        self.saved_code: list[dict[str, object]] = []
        self.saved_descriptions: list[dict[str, object]] = []
        self.saved_usages: list[ResolveOutcome] = []

    async def save_code(
        self,
        *,
        primitive_id: str | None,
        mode: str | None,
        params: dict[str, Any],
        source_tsx: str | None,
        compiled_js: str | None,
        labels: dict[str, str] | None = None,
        version: int,
        part_id: UUID,
        widget_program: dict[str, object] | None = None,
    ) -> UUID:
        """Record the saved code widget and return its id."""
        self.saved_code.append(
            {
                "primitive_id": primitive_id,
                "mode": mode,
                "params": params,
                "source_tsx": source_tsx,
                "compiled_js": compiled_js,
                "widget_program": widget_program,
                "labels": labels,
                "version": version,
                "part_id": part_id,
            }
        )
        return self.widget_id

    async def add_descriptions(
        self,
        widget_id: UUID,
        description: str,
        paraphrases: list[str],
        embeddings: list[list[float]],
    ) -> list[WidgetDescriptionRecord]:
        """Record the descriptions that are indexed for the search."""
        self.saved_descriptions.append(
            {
                "widget_id": widget_id,
                "description": description,
                "paraphrases": list(paraphrases),
                "embeddings": len(embeddings),
            }
        )
        return []

    async def save_usage(
        self,
        part_id: UUID,
        outcome: ResolveOutcome,
        position: int = 0,
    ) -> WidgetUsageRecord:
        """Record the usage row of the resolution."""
        self.saved_usages.append(outcome)
        return WidgetUsageRecord(
            id=uuid4(),
            part_id=part_id,
            widget_id=outcome.widget_id,
            directive_ref=outcome.directive_ref,
            params=outcome.params,
            position=position,
            status=UsageStatus.READY if outcome.status == "ready" else UsageStatus.FALLBACK,
            created_at=now(),
        )


class FakeEmbeddings(EmbeddingServiceInterface):
    """Embeddings that return one vector per text."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one fixed vector per text."""
        self.calls.append(list(texts))
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]


class EmptySearch(WidgetSearch):
    """Search that never finds a candidate."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def search(
        self,
        intent: str,
        k: int = 5,
        primitive_hint: str | None = None,
    ) -> list[WidgetCandidate]:
        """Return no candidates at all."""
        self.calls.append(intent)
        return []


class NoopReranker(Reranker):
    """Reranker that never chooses a candidate."""

    def __init__(self) -> None:
        """Skip the model of the production reranker."""

    async def choose(
        self,
        request: MainPassDirective,
        candidates: Sequence[WidgetCandidate],
    ) -> RerankVerdict | None:
        """Return no verdict."""
        return None


class NoopAssembler(ConfigAssembler):
    """Assembler that never builds a configuration."""

    def __init__(self) -> None:
        """Skip the model of the production assembler."""

    async def build(self, directive: MainPassDirective) -> ValidConfig | None:
        """Return no configuration."""
        return None


class NoopValidator(ConfigValidator):
    """Validator that is never reached."""

    def __init__(self) -> None:
        """Skip the model of the production validator."""

    async def check(
        self,
        directive: MainPassDirective,
        config: ValidConfig,
    ) -> Any:
        """Accept everything."""
        raise AssertionError("the validator must not be reached in the synthesis branch")


class BrokenGenerator:
    """Generator whose sandbox is down.

    The generator of story 2.5 does not catch the infrastructure errors of
    the sandbox: they reach the resolver, which degrades to the fallback.
    """

    async def generate(self, request: CodegenRequest) -> CodegenResult | None:
        """Fail the way a sandbox that is unreachable fails."""
        raise SandboxUnavailableError("the sandbox is down")


class RecordingDescriber(Describer):
    """Describer that records the code widgets it describes."""

    def __init__(self) -> None:
        self.code_calls: list[dict[str, object]] = []

    async def describe_config(
        self,
        widget_id: UUID,
        config: ValidConfig,
        primitive_record: Any,
        *,
        locale: str = "ru",
    ) -> WidgetDescriptionDraft:
        """Not reached in the synthesis branch."""
        raise AssertionError("describe_config must not be reached in the synthesis branch")

    async def describe_code(
        self,
        widget_id: UUID,
        source_tsx: str,
        screenshot_base64: str,
        *,
        locale: str = "ru",
    ) -> WidgetDescriptionDraft:
        """Record the description of the generated code widget."""
        self.code_calls.append(
            {
                "widget_id": widget_id,
                "source_tsx": source_tsx,
                "screenshot_base64": screenshot_base64,
                "locale": locale,
            }
        )
        return WidgetDescriptionDraft(
            description="A generated widget that shows the three frames of the cycle.",
            paraphrases=[
                "Three frames of a cycle.",
                "The cycle shown step by step.",
                "The three stages of the cycle.",
            ],
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_directive(
    ref: str = "w1",
    *,
    mode_hint: str | None = "steps",
    params_hint: str | None = None,
    image_id: str | None = None,
) -> MainPassDirective:
    """Build a widget directive for the synthesis branch."""
    return MainPassDirective(
        ref=ref,
        kind="widget",
        intent="show the three frames of the cycle",
        source_span="The cycle has three stages: water, heat and vapour.",
        primitive_hint="three-frame",
        mode_hint=mode_hint,  # type: ignore[arg-type]
        params_hint=params_hint,
        image_id=image_id,
    )


def make_request(
    directive: MainPassDirective | None = None,
    *,
    image_ids: dict[str, UUID] | None = None,
    locale: str = "ru",
) -> ResolveRequest:
    """Build the context of the resolver."""
    return ResolveRequest(
        part_id=uuid4(),
        directive=directive or make_directive(),
        image_ids=image_ids or {},
        position=0,
        locale=locale,
    )


def clean_run() -> SandboxRunResult:
    """Build a successful result with two light captures and one dark capture."""
    return SandboxRunResult(
        ok=True,
        compiled_js="compiled js",
        console_errors=(),
        screenshots_png_base64=("light-1", "light-2", "dark-1"),
        timings={"total_ms": 12.0},
    )


def build_generator(
    llm: FakeLLMClient,
    sandbox: FakeSandbox,
    judge: Any | None = None,
) -> CodeGenerator:
    """Build the real generator of story 2.5 around the test doubles."""
    catalog = create_sample_catalog()
    return CodeGenerator(
        llm=llm,
        sandbox=sandbox,
        judge=judge or Judge(llm=llm, catalog=catalog),
        catalog=catalog,
        settings=create_settings(),
        decisions=create_decision_log(RecordingMetricsCollector()),
    )


def rejected_generator(sandbox: FakeSandbox) -> CodeGenerator:
    """Build a generator that never accepts a widget.

    The loop of story 2.5 tries three times, so three drafts and three
    verdicts are needed.
    """
    llm = FakeLLMClient(structured=[create_valid_widget() for _ in range(3)])
    judge = FakeJudge()
    for _ in range(3):
        judge.queue_verdict(JudgeVerdict(accept=False, issues=[]))
    for _ in range(3):
        sandbox.queue_result(clean_run())
    return build_generator(llm, sandbox, judge=judge)


def build_resolver(
    library: RecordingLibrary,
    generator: CodegenGenerator | None,
    describer: RecordingDescriber | None = None,
    embeddings: FakeEmbeddings | None = None,
    *,
    degrading: bool = False,
) -> Resolver:
    """Build a resolver whose only working branch is the synthesis."""
    resolver_cls = DegradingResolver if degrading else Resolver
    return resolver_cls(
        search=EmptySearch(),
        reranker=NoopReranker(),
        assembler=NoopAssembler(),
        validator=NoopValidator(),
        library=library,
        describer=describer or RecordingDescriber(),
        embeddings=embeddings or FakeEmbeddings(),
        code_generator=None if generator is None else CodegenSynthesizer(generator=generator, library=library),
    )


# ---------------------------------------------------------------------------
# The request of story 2.5
# ---------------------------------------------------------------------------


def test_codegen_request_carries_the_context_of_the_resolver() -> None:
    """The request of story 2.5 is built from the directive and the request."""
    request = make_request(make_directive("w7", mode_hint="watch"), locale="en")

    codegen_request = build_codegen_request(request)

    assert codegen_request.part_id == str(request.part_id)
    assert codegen_request.directive_ref == "w7"
    assert codegen_request.intent == "show the three frames of the cycle"
    assert codegen_request.source_fragment == "The cycle has three stages: water, heat and vapour."
    assert codegen_request.mode == "watch"
    assert codegen_request.locale == "en"
    assert json.loads(codegen_request.params_hint_json) == {}


@pytest.mark.parametrize(
    ("mode_hint", "expected"),
    [
        ("watch", "watch"),
        ("steps", "steps"),
        ("predict", "predict"),
        ("break", "steps"),
        ("tweak", "steps"),
        (None, "steps"),
    ],
)
def test_codegen_mode_follows_the_primitive_mode(mode_hint: str | None, expected: str) -> None:
    """The five primitive modes are mapped to the three modes of the sandbox."""
    codegen_request = build_codegen_request(make_request(make_directive(mode_hint=mode_hint)))

    assert codegen_request.mode == expected


def test_params_hint_is_always_a_json_object() -> None:
    """A free-text hint is carried as a JSON object, a JSON hint is kept."""
    assert params_hint_json(None) == "{}"
    assert params_hint_json("") == "{}"
    assert json.loads(params_hint_json('{"count": 3}')) == {"count": 3}
    assert json.loads(params_hint_json("three stages")) == {"hint": "three stages"}


# ---------------------------------------------------------------------------
# The successful synthesis
# ---------------------------------------------------------------------------


async def test_accepted_widget_is_saved_in_the_library() -> None:
    """The generator accepted a widget: it is saved and handed back."""
    llm = FakeLLMClient(structured=[create_valid_widget(), JudgeVerdict(accept=True, issues=[])])
    sandbox = FakeSandbox()
    sandbox.queue_result(clean_run())
    library = RecordingLibrary()

    synthesizer = CodegenSynthesizer(generator=build_generator(llm, sandbox), library=library)

    generated = await synthesizer.generate(make_request())

    assert generated is not None
    assert generated.widget_id == library.widget_id
    assert generated.params == {"categories": "A,B,C", "values": 10}
    assert generated.source_tsx == create_valid_widget().source_tsx
    assert generated.screenshot_base64 == "light-1"

    assert len(library.saved_code) == 1
    saved = library.saved_code[0]
    assert saved["primitive_id"] is None
    assert saved["mode"] == "steps"
    assert saved["params"] == {"categories": "A,B,C", "values": 10}
    assert saved["compiled_js"] == "compiled js"
    assert saved["labels"] == create_valid_widget().labels
    assert saved["source_tsx"] == create_valid_widget().source_tsx


async def test_the_sandbox_receives_the_request_of_the_directive() -> None:
    """The sandbox renders the parameters of the draft in the mode of the directive."""
    llm = FakeLLMClient(structured=[create_valid_widget(), JudgeVerdict(accept=True, issues=[])])
    sandbox = FakeSandbox()
    sandbox.queue_result(clean_run())

    synthesizer = CodegenSynthesizer(
        generator=build_generator(llm, sandbox),
        library=RecordingLibrary(),
    )

    await synthesizer.generate(make_request(make_directive(mode_hint="watch"), locale="en"))

    assert sandbox.request_count == 1
    sandbox_request = sandbox.requests[0]
    assert sandbox_request.mode == "watch"
    assert sandbox_request.locale == "en"
    assert sandbox_request.labels == create_valid_widget().labels
    assert sandbox_request.param_sets[0] == {"categories": "A,B,C", "values": 10}


async def test_the_resolver_returns_the_generated_widget() -> None:
    """The resolver reports the generated widget and describes it for the search."""
    llm = FakeLLMClient(structured=[create_valid_widget(), JudgeVerdict(accept=True, issues=[])])
    sandbox = FakeSandbox()
    sandbox.queue_result(clean_run())
    library = RecordingLibrary()
    describer = RecordingDescriber()
    embeddings = FakeEmbeddings()

    resolver = build_resolver(
        library,
        generator=build_generator(llm, sandbox),
        describer=describer,
        embeddings=embeddings,
    )
    request = make_request(locale="en")

    outcome = await resolver.resolve(request)

    assert outcome.decision == "generated"
    assert outcome.status == "ready"
    assert outcome.widget_id == library.widget_id
    assert outcome.params == {"categories": "A,B,C", "values": 10}

    # The new widget is described and indexed, so the next search finds it.
    assert len(describer.code_calls) == 1
    assert describer.code_calls[0]["screenshot_base64"] == "light-1"
    assert describer.code_calls[0]["locale"] == "en"
    assert len(library.saved_descriptions) == 1
    assert library.saved_descriptions[0]["embeddings"] == 4
    assert embeddings.calls == [
        [
            "A generated widget that shows the three frames of the cycle.",
            "Three frames of a cycle.",
            "The cycle shown step by step.",
            "The three stages of the cycle.",
        ]
    ]


# ---------------------------------------------------------------------------
# The fallback
# ---------------------------------------------------------------------------


async def test_a_rejected_widget_leaves_the_resolver_without_a_widget() -> None:
    """The generator accepted nothing: the synthesizer returns nothing."""
    sandbox = FakeSandbox()
    library = RecordingLibrary()

    synthesizer = CodegenSynthesizer(generator=rejected_generator(sandbox), library=library)

    generated = await synthesizer.generate(make_request())

    assert generated is None
    assert library.saved_code == []


async def test_the_resolver_falls_back_to_the_text() -> None:
    """Without an accepted widget the resolver falls back to the text."""
    sandbox = FakeSandbox()
    library = RecordingLibrary()

    resolver = build_resolver(library, generator=rejected_generator(sandbox))

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == "fallback"
    assert outcome.status == "fallback"
    assert outcome.widget_id is None
    assert outcome.params == {"fallback": "text"}
    assert library.saved_code == []


async def test_the_resolver_falls_back_to_the_picture() -> None:
    """With a picture for the directive the fallback shows the picture."""
    sandbox = FakeSandbox()
    library = RecordingLibrary()
    image_id = uuid4()

    resolver = build_resolver(library, generator=rejected_generator(sandbox))

    outcome = await resolver.resolve(make_request(make_directive(image_id="img_1"), image_ids={"img_1": image_id}))

    assert outcome.decision == "fallback"
    assert outcome.params == {"fallback": "image", "image_id": str(image_id)}


async def test_without_a_generator_the_resolver_keeps_the_fallback() -> None:
    """The working configuration has no sandbox: the fallback stays the default."""
    library = RecordingLibrary()

    resolver = build_resolver(library, generator=None)

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == "fallback"
    assert outcome.params == {"fallback": "text"}
    assert library.saved_usages[0].status == "fallback"


@pytest.mark.parametrize(
    ("module", "captures"),
    [
        (None, ("light-1", "light-2", "dark-1")),
        ("compiled js", ()),
    ],
)
async def test_an_incomplete_sandbox_result_never_reaches_the_library(
    module: str | None,
    captures: tuple[str, ...],
) -> None:
    llm = FakeLLMClient(structured=[create_valid_widget() for _ in range(3)])
    sandbox = FakeSandbox()
    for _ in range(3):
        sandbox.queue_result(SandboxRunResult(ok=True, compiled_js=module, screenshots_png_base64=captures))
    library = RecordingLibrary()
    resolver = build_resolver(library, generator=build_generator(llm, sandbox))

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == "fallback"
    assert [request.purpose for request in llm.requests] == ["codegen"] * 3
    assert library.saved_code == []
    assert library.saved_descriptions == []


async def test_a_broken_generator_degrades_into_the_fallback() -> None:
    """The sandbox is down: the resolver degrades and falls back."""
    library = RecordingLibrary()

    resolver = build_resolver(library, generator=BrokenGenerator(), degrading=True)

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == "fallback"
    assert outcome.params == {"fallback": "text"}
    assert [item.stage for item in outcome.degradations] == ["synthesize"]
    assert outcome.degradations[0].reason == "SandboxUnavailableError"
    assert outcome.degradations[0].fallback == "fallback"
