"""InstrumentedResolver: the decision of the resolver is observable (story 2.4).

The resolver is composed as ``InstrumentedResolver(DegradingResolver(...))``:
the stages degrade as usual and the decision of every directive is written
to the journal ``grasp.decisions`` and counted in Prometheus as
``resolver_decisions_total{decision}``.
"""

import logging
from time import perf_counter

from src.app.contracts.solver.resolve import ResolveOutcome, ResolveRequest
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.observability.decision_log import DecisionLog
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.degrading_resolver import DegradingResolver
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.resolver.resolver import CodeGenerator, ResolutionTrace
from src.app.services.solver.search.widget_search import WidgetSearch

logger = logging.getLogger(__name__)


class InstrumentedResolver(DegradingResolver):
    """Resolver that writes the decision event and its Prometheus counter."""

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
        decision_log: DecisionLog,
    ) -> None:
        super().__init__(
            search=search,
            reranker=reranker,
            assembler=assembler,
            validator=validator,
            library=library,
            describer=describer,
            embeddings=embeddings,
            code_generator=code_generator,
        )
        self._decision_log = decision_log

    async def _on_decided(
        self,
        request: ResolveRequest,
        outcome: ResolveOutcome,
        trace: ResolutionTrace,
    ) -> None:
        self._decision_log.resolver_decision(
            part_id=str(request.part_id),
            directive_ref=request.directive.ref,
            decision=outcome.decision,
            widget_id=str(outcome.widget_id) if outcome.widget_id is not None else None,
            candidates=[(str(candidate.widget_id), candidate.distance) for candidate in trace.candidates],
            reason=trace.reason,
            duration_ms=int((perf_counter() - trace.started_at) * 1000),
            degradations=trace.degradations,
            issues=trace.issues,
            deduplicated=outcome.deduplicated,
        )


__all__ = ["InstrumentedResolver"]
