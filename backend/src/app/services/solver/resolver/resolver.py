"""Main resolver algorithm (story 2.4).

Turns one widget directive into a WidgetUsage row through a cascade of
stages: search -> rerank -> reuse/adapt -> configure -> synthesize ->
fallback.

The base class is strict: the error of a stage propagates to the caller.
``DegradingResolver`` catches the errors of the stages and continues with
the next branch, ``InstrumentedResolver`` writes the decision event. The
resolver works with one directive and keeps no state between calls.
"""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from time import perf_counter
from typing import Any, Protocol, TypeVar
from uuid import UUID

from src.app.contracts.solver.degradation import Degradation
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveOutcome, ResolveRequest
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.solver.widget_candidate import WidgetCandidate
from src.app.contracts.widgets import WidgetKind
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.config_assembler import ConfigAssembler, InvalidConfigDraft
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.fallback import fallback_outcome
from src.app.services.solver.resolver.llm_outputs import ConfigDraft
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.search.widget_search import WidgetSearch

logger = logging.getLogger(__name__)

T = TypeVar("T")

SEARCH_TOP_K = 5


@dataclass(frozen=True, slots=True)
class GeneratedWidget:
    """Result of the synthesis branch; story 2.5 writes the code widget.

    ``source_tsx`` and ``screenshot_base64`` are what the resolver needs to
    describe the new widget for the search index; they are empty when the
    generator could not provide them.
    """

    widget_id: UUID
    params: dict[str, object]
    source_tsx: str = ""
    screenshot_base64: str | None = None


class CodeGenerator(Protocol):
    """Seam of story 2.5: generates a code widget for one directive.

    The whole context of the resolution is passed, so the generator can build
    its own request (story 2.5) from it.
    """

    async def generate(self, request: ResolveRequest) -> GeneratedWidget | None: ...


@dataclass(slots=True)
class ResolutionTrace:
    """What one resolution saw; it lives only inside one ``resolve`` call."""

    started_at: float
    candidates: list[WidgetCandidate] = field(default_factory=list)
    reason: str = ""
    issues: list[str] = field(default_factory=list)
    degradations: list[Degradation] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RerankDecision:
    candidate: WidgetCandidate | None
    reason: str
    fits_as_is: bool


class Resolver:
    """Strict resolver: the errors of the stages propagate outward."""

    def __init__(
        self,
        *,
        search: WidgetSearch,
        reranker: Reranker,
        assembler: ConfigAssembler,
        validator: ConfigValidator,
        library: WidgetLibrary,
        describer: Describer,
        embeddings: EmbeddingServiceInterface,
        code_generator: CodeGenerator | None = None,
    ) -> None:
        self._search = search
        self._reranker = reranker
        self._assembler = assembler
        self._validator = validator
        self._library = library
        self._describer = describer
        self._embeddings = embeddings
        self._code_generator = code_generator

    async def resolve(self, request: ResolveRequest) -> ResolveOutcome:
        """Resolve one directive to a WidgetUsage outcome."""
        trace = ResolutionTrace(started_at=perf_counter())
        outcome = await self._decide(request, trace)
        outcome = replace(outcome, degradations=tuple(trace.degradations))

        # A failure of the usage write is not degraded: the part restarts.
        await self._library.save_usage(request.part_id, outcome, position=request.position)
        await self._on_decided(request, outcome, trace)
        return outcome

    async def _on_decided(
        self,
        request: ResolveRequest,
        outcome: ResolveOutcome,
        trace: ResolutionTrace,
    ) -> None:
        """Hook after the decision; the instrumented resolver logs here."""
        return None

    async def _decide(
        self,
        request: ResolveRequest,
        trace: ResolutionTrace,
    ) -> ResolveOutcome:
        directive = request.directive

        candidates: list[WidgetCandidate] = await self._stage(
            trace,
            "search",
            "configure",
            default=[],
            action=lambda: self._search.search(
                directive.intent,
                k=SEARCH_TOP_K,
                primitive_hint=directive.primitive_hint,
            ),
        )
        trace.candidates = list(candidates)

        if candidates:
            verdict = await self._stage(
                trace,
                "rerank",
                "configure",
                default=None,
                action=lambda: self.rerank(directive, candidates),
            )
            if verdict is not None:
                trace.reason = verdict.reason
                candidate = verdict.candidate
                if candidate is not None:
                    if verdict.fits_as_is:
                        reused = await self._stage(
                            trace,
                            "reuse",
                            "configure",
                            default=None,
                            action=lambda: self._reuse(request, candidate),
                        )
                        if reused is not None:
                            return reused
                    else:
                        adapted = await self._stage(
                            trace,
                            "adapt",
                            "configure",
                            default=None,
                            action=lambda: self._adapt(request, candidate, trace),
                        )
                        if adapted is not None:
                            return adapted

        configured = await self._stage(
            trace,
            "configure",
            "synthesize",
            default=None,
            action=lambda: self._configure(request, trace),
        )
        if configured is not None:
            return configured

        if self._code_generator is not None:
            generated = await self._stage(
                trace,
                "synthesize",
                "fallback",
                default=None,
                action=lambda: self._synthesize(request, trace),
            )
            if generated is not None:
                return generated

        return fallback_outcome(request)

    async def _stage(
        self,
        trace: ResolutionTrace,
        stage: str,
        fallback: str,
        *,
        default: T,
        action: Callable[[], Awaitable[T]],
    ) -> T:
        """Execute a stage; in strict mode the error propagates."""
        return await action()

    async def rerank(self, directive: MainPassDirective, candidates: list[WidgetCandidate]) -> RerankDecision | None:
        """Run the same reranking step used by the full resolver."""
        verdict = await self._reranker.choose(directive, candidates)
        if verdict is None:
            return None
        return RerankDecision(self._candidate_by_label(candidates, verdict.choice), verdict.reason, verdict.fits_as_is)

    def _candidate_by_label(
        self,
        candidates: list[WidgetCandidate],
        label: str | None,
    ) -> WidgetCandidate | None:
        """Translate the label of the model into a candidate.

        A label outside the list of candidates is an answer of ``null`` and
        is written to the journal by the instrumented resolver.
        """
        if label is None:
            return None
        try:
            index = int(label[1:]) - 1
        except ValueError:
            index = -1
        if index < 0 or index >= len(candidates):
            logger.warning("Resolver: candidate label %s is outside the offered list.", label)
            return None
        return candidates[index]

    async def _reuse(
        self,
        request: ResolveRequest,
        candidate: WidgetCandidate,
    ) -> ResolveOutcome | None:
        """Use the found widget as it is: the data of the fragment matches."""
        return ResolveOutcome(
            directive_ref=request.directive.ref,
            decision="reused",
            status="ready",
            widget_id=candidate.widget_id,
            params=dict(candidate.params or {}),
        )

    async def _adapt(
        self,
        request: ResolveRequest,
        candidate: WidgetCandidate,
        trace: ResolutionTrace,
    ) -> ResolveOutcome | None:
        """Replace the parameters of the found widget with the new data.

        The widget itself is not copied: the new parameters are stored in
        ``widget_usages.params`` and the frontend prefers them over the
        parameters of the widget.
        """
        config = await self._assembler.adapt(candidate, request.directive)
        if config is None:
            return None

        if candidate.kind is WidgetKind.CODE:
            if not _same_shape(candidate.params or {}, config.params):
                logger.warning("Resolver: the adapted code widget has a different parameter shape.")
                return None
        else:
            if (config.primitive_id, config.mode) != (candidate.primitive_id, candidate.mode):
                return None
            check = await self._validator.check(request.directive, config)
            if not check.ok:
                trace.issues.extend(check.issues)
                return None

        return ResolveOutcome(
            directive_ref=request.directive.ref,
            decision="reused",
            status="ready",
            widget_id=candidate.widget_id,
            params=dict(config.params),
        )

    async def _configure(
        self,
        request: ResolveRequest,
        trace: ResolutionTrace,
    ) -> ResolveOutcome | None:
        """Build and validate a new configuration."""
        config = await self._validate_config(request.directive, await self._assembler.build(request.directive))
        if isinstance(config, InvalidConfigDraft):
            trace.issues.extend(config.issues)
            fixed = await self._assembler.fix(request.directive, config.draft, config.issues)
            config = await self._validate_config(request.directive, fixed)
            if isinstance(config, InvalidConfigDraft):
                trace.issues.extend(config.issues)

        if not isinstance(config, ValidConfig):
            return None

        widget_id, created = await self._library.save_config(config, part_id=request.part_id)

        await self._stage(
            trace,
            "describe",
            "unindexed_widget",
            default=None,
            action=lambda: self._describe_config_widget(widget_id, config if created else None, request.locale),
        )

        return ResolveOutcome(
            directive_ref=request.directive.ref,
            decision="configured",
            status="ready",
            widget_id=widget_id,
            params=dict(config.params),
            deduplicated=not created,
        )

    async def _validate_config(
        self,
        directive: MainPassDirective,
        result: ValidConfig | InvalidConfigDraft | None,
    ) -> ValidConfig | InvalidConfigDraft | None:
        if not isinstance(result, ValidConfig):
            return result
        check = await self._validator.check(directive, result)
        if check.ok:
            return result
        draft = ConfigDraft(
            primitive_id=result.primitive_id,
            mode=result.mode,
            params_json=result.params_json or json.dumps(result.params, ensure_ascii=False),
            reason="the configuration failed validation",
        )
        return InvalidConfigDraft(draft, check.issues)

    async def _describe_config_widget(
        self,
        widget_id: UUID,
        config: ValidConfig | None,
        locale: str,
    ) -> None:
        """Index new configurations and retry indexing a previously saved one."""
        if config is None:
            config = await self._library.unindexed_config(widget_id)
            if config is None:
                return
        record = await self._assembler.primitive_record(config.primitive_id)
        if record is None:
            raise LookupError(f"primitive {config.primitive_id} is not in the catalog")

        draft = await self._describer.describe_config(widget_id, config, record, locale=locale)
        texts = [draft.description, *draft.paraphrases]
        vectors = await self._embeddings.embed(texts)
        if len(vectors) != len(texts):
            raise ValueError("the embedding service returned a different number of vectors")

        await self._library.add_descriptions(widget_id, draft.description, draft.paraphrases, vectors)

    async def _synthesize(
        self,
        request: ResolveRequest,
        trace: ResolutionTrace,
    ) -> ResolveOutcome | None:
        """Synthesis branch: the generator of story 2.5 writes a code widget."""
        if self._code_generator is None:
            return None
        generated = await self._code_generator.generate(request)
        if generated is None:
            return None
        if generated.screenshot_base64 is not None:
            await self._stage(
                trace,
                "describe",
                "unindexed_widget",
                default=None,
                action=lambda: self._describe_code_widget(generated, request.locale),
            )
        return ResolveOutcome(
            directive_ref=request.directive.ref,
            decision="generated",
            status="ready",
            widget_id=generated.widget_id,
            params=dict(generated.params),
        )

    async def _describe_code_widget(self, generated: GeneratedWidget, locale: str) -> None:
        """Describe a generated code widget and index the descriptions."""
        draft = await self._describer.describe_code(
            generated.widget_id,
            generated.source_tsx,
            generated.screenshot_base64 or "",
            locale=locale,
        )
        texts = [draft.description, *draft.paraphrases]
        vectors = await self._embeddings.embed(texts)
        if len(vectors) != len(texts):
            raise ValueError("the embedding service returned a different number of vectors")

        await self._library.add_descriptions(generated.widget_id, draft.description, draft.paraphrases, vectors)


def _value_type(value: object) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return type(value).__name__


def _same_shape(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """Compare the keys and the value types of two parameter objects."""
    if expected.keys() != actual.keys():
        return False
    return all(_value_type(expected[key]) == _value_type(actual[key]) for key in expected)


__all__ = ["CodeGenerator", "GeneratedWidget", "ResolutionTrace", "Resolver"]
