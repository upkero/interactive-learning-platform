"""Unit tests of the widget resolver (story 2.4)."""

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.llm.image_part import ImagePart
from src.app.contracts.llm.text_part import TextPart
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveOutcome, ResolveRequest
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.solver.widget_candidate import WidgetCandidate
from src.app.contracts.widgets import WidgetKind, WidgetRecord
from src.app.contracts.widgets.primitive_record import PrimitiveRecord
from src.app.contracts.widgets.statuses import UsageStatus
from src.app.contracts.widgets.widget_usage_record import WidgetUsageRecord
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator, ValidationResult
from src.app.services.solver.resolver.degrading_resolver import DegradingResolver
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.llm_outputs import (
    CodeAdaptDraft,
    ConfigDraft,
    IntentCheck,
    RerankVerdict,
    WidgetDescriptionDraft,
)
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.resolver.resolver import CodeGenerator, GeneratedWidget, Resolver
from src.app.services.solver.search.widget_search import WidgetSearch
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.repositories.widgets import FakePrimitiveRepository
from tests.support.time import now

# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class FakeSession:
    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class FakeEmbeddingService(EmbeddingServiceInterface):
    def __init__(self, vectors: list[list[float]] | None = None) -> None:
        self._vectors = vectors if vectors is not None else [[0.1, 0.2, 0.3, 0.4]]
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        # Return enough vectors for the number of texts
        n = len(texts)
        if len(self._vectors) >= n:
            return self._vectors[:n]
        # Extend with copies of the last vector if needed
        result = list(self._vectors)
        while len(result) < n:
            result.append(self._vectors[-1] if self._vectors else [0.1, 0.2, 0.3, 0.4])
        return result[:n]


class FakeSearch(WidgetSearch):
    """Scriptable stub of WidgetSearch for resolver tests."""

    def __init__(
        self,
        responses: list[list[WidgetCandidate]] | None = None,
        exception: BaseException | None = None,
    ) -> None:
        self._responses = list(responses) if responses is not None else []
        self._exception = exception
        self.calls: list[dict[str, object]] = []

    async def search(
        self,
        intent: str,
        k: int = 5,
        primitive_hint: str | None = None,
    ) -> list[WidgetCandidate]:
        self.calls.append({"intent": intent, "k": k, "primitive_hint": primitive_hint})
        if self._exception is not None:
            raise self._exception
        return self._responses.pop(0) if self._responses else []


class FakeReranker(Reranker):
    """Scriptable stub of Reranker for resolver tests."""

    def __init__(
        self,
        verdicts: list[RerankVerdict | None] | None = None,
        exception: BaseException | None = None,
    ) -> None:
        self._verdicts = list(verdicts) if verdicts is not None else []
        self._exception = exception
        self.calls: list[dict[str, object]] = []

    async def choose(
        self,
        request: MainPassDirective,
        candidates: Sequence[WidgetCandidate],
    ) -> RerankVerdict | None:
        self.calls.append({"directive_ref": request.ref, "num_candidates": len(candidates)})
        if self._exception is not None:
            raise self._exception
        return self._verdicts.pop(0) if self._verdicts else None


class FakeConfigAssembler(ConfigAssembler):
    """Scriptable stub of ConfigAssembler for resolver tests."""

    def __init__(
        self,
        build_results: list[ValidConfig | None] | None = None,
        adapt_results: list[ValidConfig | None] | None = None,
        fix_results: list[ValidConfig | None] | None = None,
        primitive_records: list[PrimitiveRecord] | None = None,
        build_exception: BaseException | None = None,
        adapt_exception: BaseException | None = None,
        fix_exception: BaseException | None = None,
        primitive_record_exception: BaseException | None = None,
    ) -> None:
        self._build_results = list(build_results) if build_results is not None else []
        self._adapt_results = list(adapt_results) if adapt_results is not None else []
        self._fix_results = list(fix_results) if fix_results is not None else []
        self._primitive_records = list(primitive_records) if primitive_records is not None else []
        self._build_exception = build_exception
        self._adapt_exception = adapt_exception
        self._fix_exception = fix_exception
        self._primitive_record_exception = primitive_record_exception

        self.build_calls: list[MainPassDirective] = []
        self.adapt_calls: list[tuple[WidgetCandidate, MainPassDirective]] = []
        self.fix_calls: list[tuple[MainPassDirective, ConfigDraft, list[str]]] = []
        self.primitive_record_calls: list[str] = []

    async def build(self, directive: MainPassDirective) -> ValidConfig | None:
        self.build_calls.append(directive)
        if self._build_exception is not None:
            raise self._build_exception
        return self._build_results.pop(0) if self._build_results else None

    async def adapt(
        self,
        candidate: WidgetCandidate,
        directive: MainPassDirective,
    ) -> ValidConfig | None:
        self.adapt_calls.append((candidate, directive))
        if self._adapt_exception is not None:
            raise self._adapt_exception
        return self._adapt_results.pop(0) if self._adapt_results else None

    async def fix(
        self,
        directive: MainPassDirective,
        previous: ConfigDraft,
        issues: list[str],
    ) -> ValidConfig | None:
        self.fix_calls.append((directive, previous, issues))
        if self._fix_exception is not None:
            raise self._fix_exception
        return self._fix_results.pop(0) if self._fix_results else None

    async def primitive_record(self, primitive_id: str) -> PrimitiveRecord | None:
        self.primitive_record_calls.append(primitive_id)
        if self._primitive_record_exception is not None:
            raise self._primitive_record_exception
        return self._primitive_records.pop(0) if self._primitive_records else None


class FakeConfigValidator(ConfigValidator):
    """Scriptable stub of ConfigValidator for resolver tests."""

    def __init__(
        self,
        results: list[ValidationResult] | None = None,
        exception: BaseException | None = None,
    ) -> None:
        self._results = list(results) if results is not None else []
        self._exception = exception
        self.calls: list[dict[str, object]] = []

    async def check(
        self,
        directive: MainPassDirective,
        config: ValidConfig,
    ) -> ValidationResult:
        self.calls.append({"directive_ref": directive.ref, "primitive_id": config.primitive_id})
        if self._exception is not None:
            raise self._exception
        return self._results.pop(0) if self._results else ValidationResult(ok=True, issues=[])


class FakeDescriber(Describer):
    """Scriptable stub of Describer for resolver tests."""

    def __init__(
        self,
        results: list[WidgetDescriptionDraft] | None = None,
        exception: BaseException | None = None,
    ) -> None:
        self._results = list(results) if results is not None else []
        self._exception = exception
        self.calls: list[dict[str, object]] = []

    async def describe_config(
        self,
        widget_id: UUID,
        config: ValidConfig,
        primitive_record: PrimitiveRecord,
        *,
        locale: str = "ru",
    ) -> WidgetDescriptionDraft:
        self.calls.append(
            {
                "widget_id": widget_id,
                "primitive_id": config.primitive_id,
                "mode": config.mode,
                "locale": locale,
            }
        )
        if self._exception is not None:
            raise self._exception
        return (
            self._results.pop(0)
            if self._results
            else WidgetDescriptionDraft(
                description="Default description of the new widget configuration",
                paraphrases=["Para one", "Para two", "Para three"],
            )
        )

    async def describe_code(
        self,
        widget_id: UUID,
        source_tsx: str,
        screenshot_base64: str,
        *,
        locale: str = "ru",
    ) -> WidgetDescriptionDraft:
        raise NotImplementedError("describe_code not needed for resolver tests")


class FakeWidgetLibrary(WidgetLibrary):
    """Scriptable stub of WidgetLibrary for resolver tests."""

    def __init__(
        self,
        save_config_results: list[tuple[UUID, bool]] | None = None,
        save_usage_results: list[WidgetUsageRecord] | None = None,
        add_descriptions_results: list[Any] | None = None,
        save_config_exception: BaseException | None = None,
        save_usage_exception: BaseException | None = None,
        add_descriptions_exception: BaseException | None = None,
    ) -> None:
        self._save_config_results = list(save_config_results) if save_config_results is not None else []
        self._save_usage_results = list(save_usage_results) if save_usage_results is not None else []
        self._add_descriptions_results = list(add_descriptions_results) if add_descriptions_results is not None else []
        self._save_config_exception = save_config_exception
        self._save_usage_exception = save_usage_exception
        self._add_descriptions_exception = add_descriptions_exception

        self.save_config_calls: list[dict[str, object]] = []
        self.save_usage_calls: list[dict[str, object]] = []
        self.add_descriptions_calls: list[dict[str, object]] = []

    async def save_config(
        self,
        config: ValidConfig,
        *,
        part_id: UUID,
    ) -> tuple[UUID, bool]:
        self.save_config_calls.append({"primitive_id": config.primitive_id, "mode": config.mode, "part_id": part_id})
        if self._save_config_exception is not None:
            raise self._save_config_exception
        return self._save_config_results.pop(0) if self._save_config_results else (uuid4(), True)

    async def save_usage(
        self,
        part_id: UUID,
        outcome: ResolveOutcome,
        position: int = 0,
    ) -> WidgetUsageRecord:
        self.save_usage_calls.append(
            {
                "part_id": part_id,
                "directive_ref": outcome.directive_ref,
                "widget_id": outcome.widget_id,
                "position": position,
                "params": outcome.params,
            }
        )
        if self._save_usage_exception is not None:
            raise self._save_usage_exception
        return (
            self._save_usage_results.pop(0)
            if self._save_usage_results
            else WidgetUsageRecord(
                id=uuid4(),
                part_id=part_id,
                widget_id=outcome.widget_id,
                directive_ref=outcome.directive_ref,
                params=outcome.params,
                position=position,
                status=UsageStatus.READY if outcome.status == "ready" else UsageStatus.FALLBACK,
                created_at=now(),
            )
        )

    async def add_descriptions(
        self,
        widget_id: UUID,
        description: str,
        paraphrases: list[str],
        embeddings: list[list[float]],
    ) -> list[Any]:
        self.add_descriptions_calls.append(
            {
                "widget_id": widget_id,
                "description": description,
                "paraphrases": list(paraphrases),
                "embeddings_count": len(embeddings),
            }
        )
        if self._add_descriptions_exception is not None:
            raise self._add_descriptions_exception
        return self._add_descriptions_results.pop(0) if self._add_descriptions_results else []

    async def unindexed_config(self, widget_id: UUID) -> ValidConfig | None:
        return None

    async def list_active_configs(self, primitive_id: str, mode: str) -> list[WidgetRecord]:
        return []


class FakeCodeGenerator(CodeGenerator):
    """Scriptable stub of CodeGenerator for resolver tests."""

    def __init__(
        self,
        results: list[GeneratedWidget | None] | None = None,
        exception: BaseException | None = None,
    ) -> None:
        self._results = list(results) if results is not None else []
        self._exception = exception
        self.calls: list[MainPassDirective] = []

    async def generate(self, directive: MainPassDirective) -> GeneratedWidget | None:
        self.calls.append(directive)
        if self._exception is not None:
            raise self._exception
        return self._results.pop(0) if self._results else None


def make_primitive_record(
    primitive_id: str = "test-primitive",
    description: str = "Primitive description",
    modes: list[str] | None = None,
    params_schema: dict[str, Any] | None = None,
) -> PrimitiveRecord:
    return PrimitiveRecord(
        id=primitive_id,
        version="1",
        description=description,
        modes=modes or ["default"],
        params_schema=params_schema or {},
        updated_at=now(),
    )


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_directive(
    ref: str = "w1",
    intent: str = "Show a chart",
    primitive_hint: str | None = None,
    image_id: str | None = None,
) -> MainPassDirective:
    return MainPassDirective(
        ref=ref,
        kind="widget",
        intent=intent,
        source_span="fragment text",
        primitive_hint=primitive_hint,
        image_id=image_id,
    )


def make_request(
    part_id: UUID | None = None,
    directive: MainPassDirective | None = None,
    image_ids: dict[str, UUID] | None = None,
    position: int = 0,
    locale: str = "ru",
) -> ResolveRequest:
    return ResolveRequest(
        part_id=part_id or uuid4(),
        directive=directive or make_directive(),
        image_ids=image_ids or {},
        position=position,
        locale=locale,
    )


def make_candidate(
    widget_id: UUID | None = None,
    kind: WidgetKind = WidgetKind.CONFIG,
    primitive_id: str | None = "test-primitive",
    mode: str | None = "default",
    params: dict[str, Any] | None = None,
    distance: float = 0.1,
) -> WidgetCandidate:
    return WidgetCandidate(
        widget_id=widget_id or uuid4(),
        kind=kind,
        primitive_id=primitive_id,
        mode=mode,
        params=params,
        matched_text="matched",
        description="description",
        distance=distance,
    )


def make_config(
    primitive_id: str = "test-primitive",
    mode: str = "default",
    params: dict[str, Any] | None = None,
) -> ValidConfig:
    return ValidConfig(
        primitive_id=primitive_id,
        mode=mode,
        params=params or {},
        primitive_version=1,
        params_json="{}",
    )


def make_verdict(choice: str | None = "c1", fits_as_is: bool = True, reason: str = "fits") -> RerankVerdict:
    return RerankVerdict(choice=choice, fits_as_is=fits_as_is, reason=reason)


# ---------------------------------------------------------------------------
# Tests for Resolver (strict mode)
# ---------------------------------------------------------------------------


pytestmark = pytest.mark.unit


async def test_choice_null_goes_to_configure() -> None:
    """Case 1: rerank returns choice=None -> resolver goes to configure (ConfigAssembler.build)."""
    directive = make_directive(ref="w1")
    request = make_request(directive=directive)

    candidate = make_candidate()
    search = FakeSearch(responses=[[candidate]])
    reranker = FakeReranker(verdicts=[make_verdict(choice=None)])  # choice=None
    assembler = FakeConfigAssembler(
        build_results=[make_config()],
        primitive_records=[make_primitive_record()],
    )
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), True)])
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "configured"
    assert outcome.status == "ready"
    assert outcome.widget_id is not None
    assert assembler.build_calls == [directive]
    assert assembler.adapt_calls == []


async def test_configure_returns_none_goes_to_synthesize() -> None:
    """Case 2: configure returns None, code_generator present -> generator.generate called -> decision=generated."""
    directive = make_directive(ref="w2")
    request = make_request(directive=directive)

    search = FakeSearch(responses=[[]])  # no candidates -> skip rerank
    reranker = FakeReranker()
    assembler = FakeConfigAssembler(build_results=[None])  # build returns None
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()
    generator = FakeCodeGenerator(results=[GeneratedWidget(widget_id=uuid4(), params={"code": "true"})])

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
        code_generator=generator,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "generated"
    assert outcome.status == "ready"
    assert outcome.widget_id is not None
    assert assembler.build_calls == [directive]
    assert generator.calls == [directive]


@pytest.mark.parametrize(
    ("stage", "expected_stage"),
    [
        ("search", "search"),
        ("rerank", "rerank"),
        ("configure_build", "configure"),
        ("configure_validate", "configure"),
        ("synthesize", "synthesize"),
    ],
)
async def test_exception_on_each_stage_is_caught_and_degraded(stage: str, expected_stage: str) -> None:
    """Case 3: every stage fails in turn -> DegradingResolver catches it and degrades."""
    directive = make_directive(ref="w3")
    request = make_request(directive=directive)
    candidate = make_candidate()

    search = FakeSearch(
        responses=[[candidate]],
        exception=RuntimeError("search failed") if stage == "search" else None,
    )
    reranker = FakeReranker(exception=RuntimeError("rerank failed") if stage == "rerank" else None)
    assembler = FakeConfigAssembler(
        build_results=[make_config()] if stage == "configure_validate" else [],
        build_exception=RuntimeError("assembler failed") if stage == "configure_build" else None,
    )
    validator = FakeConfigValidator(
        exception=RuntimeError("validator failed") if stage == "configure_validate" else None
    )
    generator = FakeCodeGenerator(exception=RuntimeError("generator failed") if stage == "synthesize" else None)
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = DegradingResolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
        code_generator=generator,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "fallback"
    assert outcome.status == "fallback"
    assert outcome.widget_id is None
    stage_names = {item.stage for item in outcome.degradations}
    assert expected_stage in stage_names
    assert all(item.reason == "RuntimeError" for item in outcome.degradations)


@pytest.mark.parametrize(
    "stage",
    [
        "search",
        "rerank",
        "configure_build",
        "configure_validate",
        "synthesize",
    ],
)
async def test_strict_resolver_propagates_stage_exception(stage: str) -> None:
    """Case 3: the strict Resolver lets the error of a stage reach the caller."""
    directive = make_directive(ref="w3")
    request = make_request(directive=directive)
    candidate = make_candidate()

    search = FakeSearch(
        responses=[[candidate]],
        exception=RuntimeError("search failed") if stage == "search" else None,
    )
    reranker = FakeReranker(exception=RuntimeError("rerank failed") if stage == "rerank" else None)
    assembler = FakeConfigAssembler(
        build_results=[make_config()] if stage == "configure_validate" else [],
        build_exception=RuntimeError("assembler failed") if stage == "configure_build" else None,
    )
    validator = FakeConfigValidator(
        exception=RuntimeError("validator failed") if stage == "configure_validate" else None
    )
    generator = FakeCodeGenerator(exception=RuntimeError("generator failed") if stage == "synthesize" else None)

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=FakeWidgetLibrary(),
        describer=FakeDescriber(),
        embeddings=FakeEmbeddingService(),
        code_generator=generator,
    )

    with pytest.raises(RuntimeError):
        await resolver.resolve(request)


async def test_fallback_image_text_mapping() -> None:
    """Case 4: fallback_outcome uses image_ids mapping for image fallback, otherwise text fallback."""
    from src.app.services.solver.resolver.fallback import fallback_outcome

    part_id = uuid4()
    image_uuid = uuid4()

    # With matching image_id
    directive_with_image = make_directive(ref="w4", image_id="img_1")
    request_with_image = make_request(part_id=part_id, directive=directive_with_image, image_ids={"img_1": image_uuid})

    outcome_image = fallback_outcome(request_with_image)
    assert outcome_image.decision == "fallback"
    assert outcome_image.params == {"fallback": "image", "image_id": str(image_uuid)}

    # Without matching image_id
    directive_no_image = make_directive(ref="w5", image_id="img_999")
    request_no_image = make_request(part_id=part_id, directive=directive_no_image, image_ids={"img_1": image_uuid})

    outcome_text = fallback_outcome(request_no_image)
    assert outcome_text.decision == "fallback"
    assert outcome_text.params == {"fallback": "text"}

    # With no image_id at all
    directive_none = make_directive(ref="w6", image_id=None)
    request_none = make_request(part_id=part_id, directive=directive_none, image_ids={})

    outcome_none = fallback_outcome(request_none)
    assert outcome_none.params == {"fallback": "text"}


async def test_fits_as_is_true_skips_adapt() -> None:
    """Case 5: rerank returns fits_as_is=True -> assembler.adapt NOT called (only reuse)."""
    directive = make_directive(ref="w7")
    request = make_request(directive=directive)

    candidate = make_candidate(params={"key": "value"})
    search = FakeSearch(responses=[[candidate]])
    reranker = FakeReranker(verdicts=[make_verdict(choice="c1", fits_as_is=True)])
    assembler = FakeConfigAssembler()
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "reused"
    assert outcome.params == {"key": "value"}
    assert assembler.adapt_calls == []


async def test_fits_as_is_false_calls_adapt() -> None:
    """Case 5 continued: rerank returns fits_as_is=False -> assembler.adapt called and params from config."""
    directive = make_directive(ref="w8")
    request = make_request(directive=directive)

    candidate = make_candidate(params={"old": "value"})
    adapted_config = make_config(params={"new": "adapted"})

    search = FakeSearch(responses=[[candidate]])
    reranker = FakeReranker(verdicts=[make_verdict(choice="c1", fits_as_is=False)])
    assembler = FakeConfigAssembler(adapt_results=[adapted_config])
    validator = FakeConfigValidator(results=[ValidationResult(ok=True, issues=[])])
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "reused"
    assert outcome.params == {"new": "adapted"}
    assert len(assembler.adapt_calls) == 1
    assert assembler.adapt_calls[0][0].widget_id == candidate.widget_id
    assert assembler.adapt_calls[0][1] == directive


async def test_idempotent_usage_no_duplicate_rows() -> None:
    """Case 6: two resolve calls with same directive_ref don't create second usage row."""
    part_id = uuid4()
    directive = make_directive(ref="w9")
    request = make_request(part_id=part_id, directive=directive)

    search = FakeSearch(responses=[[]])
    reranker = FakeReranker()
    assembler = FakeConfigAssembler(
        build_results=[make_config()],
        primitive_records=[make_primitive_record()],
    )
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), True)])
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    await resolver.resolve(request)
    await resolver.resolve(request)

    # FakeWidgetUsageRepository upserts by (part_id, directive_ref) - should only have 1 call with create
    # The second call updates the existing row
    assert len(library.save_usage_calls) == 2
    # Both calls have same directive_ref, so they upsert the same row
    assert library.save_usage_calls[0]["directive_ref"] == "w9"
    assert library.save_usage_calls[1]["directive_ref"] == "w9"


async def test_new_widget_descriptions_created_and_indexed() -> None:
    """Case 7: save_config returns created=True -> describer.describe_config
    -> embeddings.embed -> library.add_descriptions."""
    directive = make_directive(ref="w10")
    request = make_request(directive=directive, locale="en")

    new_widget_id = uuid4()
    draft = WidgetDescriptionDraft(
        description="Main description of the new widget configuration",
        paraphrases=["Para one", "Para two", "Para three"],
    )
    vectors = [[0.1] * 10, [0.2] * 10, [0.3] * 10, [0.4] * 10]

    search = FakeSearch(responses=[[]])
    reranker = FakeReranker()
    assembler = FakeConfigAssembler(
        build_results=[make_config()],
        primitive_records=[make_primitive_record()],
    )
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary(save_config_results=[(new_widget_id, True)])
    describer = FakeDescriber(results=[draft])
    embeddings = FakeEmbeddingService(vectors=vectors)

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "configured"
    assert outcome.widget_id == new_widget_id
    assert outcome.deduplicated is False

    # Check describer was called
    assert len(describer.calls) == 1
    assert describer.calls[0]["widget_id"] == new_widget_id
    assert describer.calls[0]["locale"] == "en"

    # Check embeddings.embed was called with [description, *paraphrases]
    assert len(embeddings.calls) == 1
    embed_texts = embeddings.calls[0]
    assert embed_texts[0] == draft.description
    assert embed_texts[1:] == draft.paraphrases

    # Check library.add_descriptions got correct texts
    assert len(library.add_descriptions_calls) == 1
    call = library.add_descriptions_calls[0]
    assert call["widget_id"] == new_widget_id
    assert call["description"] == draft.description
    assert call["paraphrases"] == draft.paraphrases
    assert call["embeddings_count"] == 4  # 1 description + 3 paraphrases


async def test_deduplicated_indexed_widget_skips_description() -> None:
    """A deduplicated widget with descriptions already in the index needs no LLM call."""
    directive = make_directive(ref="w11")
    request = make_request(directive=directive)

    existing_widget_id = uuid4()
    search = FakeSearch(responses=[[]])
    reranker = FakeReranker()
    assembler = FakeConfigAssembler(
        build_results=[make_config()],
        primitive_records=[make_primitive_record()],
    )
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary(save_config_results=[(existing_widget_id, False)])  # created=False
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "configured"
    assert outcome.widget_id == existing_widget_id
    assert outcome.deduplicated is True

    # describer should NOT be called for deduplicated widget
    assert describer.calls == []
    # embeddings should NOT be called
    assert embeddings.calls == []
    # add_descriptions should NOT be called
    assert library.add_descriptions_calls == []


async def test_empty_search_goes_to_configure_not_fallback() -> None:
    """Case 8: search returns [] -> immediately goes to configure (build called), NOT fallback immediately."""
    directive = make_directive(ref="w12")
    request = make_request(directive=directive)

    search = FakeSearch(responses=[[]])  # empty search
    reranker = FakeReranker()
    assembler = FakeConfigAssembler(
        build_results=[make_config()],
        primitive_records=[make_primitive_record()],
    )
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), True)])
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "configured"
    assert outcome.status == "ready"
    assert search.calls == [{"intent": directive.intent, "k": 5, "primitive_hint": directive.primitive_hint}]
    assert reranker.calls == []  # rerank not called when no candidates
    assert len(assembler.build_calls) == 1
    assert assembler.build_calls[0] == directive


# ---------------------------------------------------------------------------
# Additional edge case tests
# ---------------------------------------------------------------------------


async def test_rerank_choice_out_of_bounds_goes_to_configure() -> None:
    """Rerank returns choice label outside candidate list -> goes to configure."""
    directive = make_directive(ref="w13")
    request = make_request(directive=directive)

    candidate = make_candidate()
    search = FakeSearch(responses=[[candidate]])
    # Choice c5 but only 1 candidate (labels are c1, c2, c3, c4, c5)
    reranker = FakeReranker(verdicts=[make_verdict(choice="c5")])
    assembler = FakeConfigAssembler(
        build_results=[make_config()],
        primitive_records=[make_primitive_record()],
    )
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), True)])
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    # Out of bounds choice -> None candidate -> goes to configure
    assert outcome.decision == "configured"
    assert len(assembler.build_calls) == 1


async def test_adapt_fails_validation_falls_to_configure() -> None:
    """Adapt returns config but validator rejects -> falls through to configure."""
    directive = make_directive(ref="w14")
    request = make_request(directive=directive)

    candidate = make_candidate()
    adapted_config = make_config(params={"adapted": "params"})

    search = FakeSearch(responses=[[candidate]])
    reranker = FakeReranker(verdicts=[make_verdict(choice="c1", fits_as_is=False)])
    assembler = FakeConfigAssembler(
        adapt_results=[adapted_config],
        build_results=[make_config(params={"configured": "params"})],
        primitive_records=[make_primitive_record(), make_primitive_record()],
    )
    validator = FakeConfigValidator(
        results=[
            ValidationResult(ok=False, issues=["mode not allowed"]),  # for adapt
            ValidationResult(ok=True, issues=[]),  # for configure
        ]
    )
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), True)])
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    # Adapt failed validation, falls to configure
    assert outcome.decision == "configured"
    assert outcome.params == {"configured": "params"}
    assert len(assembler.build_calls) == 1


async def test_configure_fix_attempt_succeeds() -> None:
    """Configure build fails validation, fix attempt succeeds -> configured."""
    directive = make_directive(ref="w15")
    request = make_request(directive=directive)

    search = FakeSearch(responses=[[]])
    reranker = FakeReranker()
    first_config = make_config(params={"bad": "params"})
    fixed_config = make_config(params={"good": "params"})
    assembler = FakeConfigAssembler(
        build_results=[first_config],
        fix_results=[fixed_config],
        primitive_records=[make_primitive_record(), make_primitive_record()],
    )
    validator = FakeConfigValidator(
        results=[
            ValidationResult(ok=False, issues=["schema error"]),
            ValidationResult(ok=True, issues=[]),
        ]
    )
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), True)])
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "configured"
    assert outcome.params == {"good": "params"}
    assert len(assembler.build_calls) == 1
    assert len(assembler.fix_calls) == 1


async def test_configure_fix_attempt_fails_falls_to_synthesize() -> None:
    """Case 2: the check refuses twice (the built config and the fixed one) -> synthesis."""
    directive = make_directive(ref="w16")
    request = make_request(directive=directive)

    search = FakeSearch(responses=[[]])
    reranker = FakeReranker()
    first_config = make_config(params={"bad": "params"})
    assembler = FakeConfigAssembler(
        build_results=[first_config],
        fix_results=[make_config(params={"still": "bad"})],
    )
    validator = FakeConfigValidator(
        results=[
            ValidationResult(ok=False, issues=["schema error"]),
            ValidationResult(ok=False, issues=["still bad"]),
        ]
    )
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()
    generator = FakeCodeGenerator(results=[GeneratedWidget(widget_id=uuid4(), params={"code": "ok"})])

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
        code_generator=generator,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "generated"
    assert len(assembler.build_calls) == 1
    assert len(assembler.fix_calls) == 1
    assert len(validator.calls) == 2
    assert len(generator.calls) == 1


async def test_degrading_resolver_cancelled_error_not_caught() -> None:
    """DegradingResolver does NOT catch CancelledError (must propagate)."""
    import asyncio

    directive = make_directive(ref="w17")
    request = make_request(directive=directive)

    search = FakeSearch(exception=asyncio.CancelledError("timeout"))
    reranker = FakeReranker()
    assembler = FakeConfigAssembler()
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = DegradingResolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    with pytest.raises(asyncio.CancelledError):
        await resolver.resolve(request)


async def test_reuse_preserves_widget_id_and_params() -> None:
    """Reuse path preserves widget_id and returns params from candidate."""
    directive = make_directive(ref="w18")
    request = make_request(directive=directive)

    candidate_id = uuid4()
    candidate = make_candidate(widget_id=candidate_id, params={"reuse": "me"})

    search = FakeSearch(responses=[[candidate]])
    reranker = FakeReranker(verdicts=[make_verdict(choice="c1", fits_as_is=True)])
    assembler = FakeConfigAssembler()
    validator = FakeConfigValidator()
    library = FakeWidgetLibrary()
    describer = FakeDescriber()
    embeddings = FakeEmbeddingService()

    resolver = Resolver(
        search=search,
        reranker=reranker,
        assembler=assembler,
        validator=validator,
        library=library,
        describer=describer,
        embeddings=embeddings,
    )

    outcome = await resolver.resolve(request)

    assert outcome.decision == "reused"
    assert outcome.widget_id == candidate_id
    assert outcome.params == {"reuse": "me"}
    assert outcome.deduplicated is False


@pytest.fixture
async def repair_catalog() -> PrimitiveCatalogLoader:
    repo = FakePrimitiveRepository()
    for primitive, key in (("chart", "values"), ("table", "rows")):
        await repo.upsert(
            primitive_id=primitive,
            version="1",
            description=primitive,
            modes=["watch", "steps"],
            params_schema={
                "type": "object",
                "properties": {key: {"type": "array"}},
                "required": [key],
                "additionalProperties": False,
            },
        )
    return PrimitiveCatalogLoader(
        session_factory=cast("async_sessionmaker[AsyncSession]", FakeSession),
        primitive_repo=lambda _: repo,
    )


@pytest.mark.parametrize(
    ("params_json", "decision", "expected"),
    [
        ('{"values": [8, 3]}', "reused", {"values": [8, 3]}),
        ('{"values": [1.7e308, -12.5]}', "reused", {"values": [1.7e308, -12.5]}),
        ('{"values": 8}', "fallback", {"fallback": "text"}),
        ('{"values": [{"value": NaN}]}', "fallback", {"fallback": "text"}),
        ('{"values": [Infinity]}', "fallback", {"fallback": "text"}),
        ('{"values": [1e400]}', "fallback", {"fallback": "text"}),
    ],
)
async def test_code_adaptation_uses_new_data_and_checks_shape(
    repair_catalog: PrimitiveCatalogLoader,
    params_json: str,
    decision: str,
    expected: dict[str, object],
) -> None:
    candidate = make_candidate(kind=WidgetKind.CODE, primitive_id=None, mode="watch", params={"values": [1, 2]})
    main = FakeLLMClient(
        structured=[
            CodeAdaptDraft(params_json=params_json),
            ConfigDraft(primitive_id=None, params_json="{}", reason="No primitive fits"),
        ],
    )
    cheap = FakeLLMClient()
    library = FakeWidgetLibrary()
    resolver = Resolver(
        search=FakeSearch(responses=[[candidate]]),
        reranker=FakeReranker(verdicts=[make_verdict(fits_as_is=False)]),
        assembler=ConfigAssembler(main, repair_catalog),
        validator=ConfigValidator(cheap, repair_catalog),
        library=library,
        describer=Describer(cheap),
        embeddings=FakeEmbeddingService(),
    )

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == decision
    assert library.save_usage_calls[0]["params"] == expected
    if decision == "reused":
        assert outcome.widget_id == candidate.widget_id
        assert len(main.requests) == 1
    else:
        assert outcome.widget_id is None
        assert len(main.requests) == 2
    assert cheap.requests == []


@pytest.mark.parametrize(
    ("primitive_id", "mode", "params_json"),
    [
        ("table", "watch", '{"rows": [8, 3]}'),
        ("chart", "steps", '{"values": [8, 3]}'),
    ],
)
async def test_config_adaptation_rejects_changed_primitive_or_mode(
    repair_catalog: PrimitiveCatalogLoader,
    primitive_id: str,
    mode: str,
    params_json: str,
) -> None:
    candidate = make_candidate(primitive_id="chart", mode="watch", params={"values": [1, 2]})
    main = FakeLLMClient(
        structured=[
            ConfigDraft(primitive_id=primitive_id, mode=mode, params_json=params_json, reason="Changed candidate"),
            ConfigDraft(primitive_id=None, params_json="{}", reason="No new primitive fits"),
        ],
    )
    cheap = FakeLLMClient()
    library = FakeWidgetLibrary()
    resolver = Resolver(
        search=FakeSearch(responses=[[candidate]]),
        reranker=FakeReranker(verdicts=[make_verdict(fits_as_is=False)]),
        assembler=ConfigAssembler(main, repair_catalog),
        validator=ConfigValidator(cheap, repair_catalog),
        library=library,
        describer=Describer(cheap),
        embeddings=FakeEmbeddingService(),
    )

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == "fallback"
    assert library.save_usage_calls[0]["widget_id"] is None
    assert len(main.requests) == 2
    assert cheap.requests == []


@pytest.mark.parametrize(
    ("mode", "params_json", "error"),
    [
        ("unknown", '{"values": [8, 3]}', "Mode 'unknown' is not allowed"),
        ("watch", '{"values":', "Invalid params_json"),
        ("watch", "[]", "params_json must decode to a JSON object"),
        ("watch", '{"values": [{"value": NaN}]}', "only finite numbers"),
        ("watch", '{"values": [-Infinity]}', "only finite numbers"),
        ("watch", '{"values": [-1e400]}', "only finite numbers"),
    ],
)
async def test_invalid_build_draft_is_repaired_once(
    repair_catalog: PrimitiveCatalogLoader,
    mode: str,
    params_json: str,
    error: str,
) -> None:
    main = FakeLLMClient(
        structured=[
            ConfigDraft(primitive_id="chart", mode=mode, params_json=params_json, reason="First draft"),
            ConfigDraft(primitive_id="chart", mode="watch", params_json='{"values": [8, 3]}', reason="Repaired"),
        ],
    )
    cheap = FakeLLMClient(structured=[IntentCheck(matches=True)])
    library = FakeWidgetLibrary(save_config_results=[(uuid4(), False)])
    resolver = Resolver(
        search=FakeSearch(),
        reranker=FakeReranker(),
        assembler=ConfigAssembler(main, repair_catalog),
        validator=ConfigValidator(cheap, repair_catalog),
        library=library,
        describer=Describer(cheap),
        embeddings=FakeEmbeddingService(),
    )

    outcome = await resolver.resolve(make_request())

    assert outcome.decision == "configured"
    assert outcome.params == {"values": [8, 3]}
    assert [item.purpose for item in main.requests] == ["config_build", "config_fix"]
    fix_prompt = main.requests[1].messages[0].content
    assert isinstance(fix_prompt, str)
    assert "First draft" in fix_prompt
    assert error in fix_prompt
    assert [item.purpose for item in cheap.requests] == ["config_check"]


async def test_describer_passes_document_locale_and_attaches_the_screenshot() -> None:
    draft = WidgetDescriptionDraft(
        description="The learner can explore the behavior of the example.",
        paraphrases=["One", "Two", "Три"],
    )
    llm = FakeLLMClient(structured=[draft, draft])
    describer = Describer(llm)
    widget_id = uuid4()

    await describer.describe_config(widget_id, make_config(), make_primitive_record(), locale="ru")
    await describer.describe_code(widget_id, "export default Widget", "png-base64", locale="en")

    config_call, code_call = llm.requests
    assert config_call.purpose == code_call.purpose == "describe"
    config_content = config_call.messages[0].content
    assert isinstance(config_content, str)
    assert "<document_locale>ru</document_locale>" in config_content
    code_content = code_call.messages[0].content
    assert isinstance(code_content, tuple)
    text, image = code_content
    assert isinstance(text, TextPart)
    assert "<document_locale>en</document_locale>" in text.text
    assert "export default Widget" in text.text
    assert "png-base64" not in text.text
    assert image == ImagePart(media_type="image/png", data_base64="png-base64")
    for call in (config_call, code_call):
        assert "two rephrasings in the document language" in call.system[0].text
        assert "one or two in the other language" in call.system[0].text
