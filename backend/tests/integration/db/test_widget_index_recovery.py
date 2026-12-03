"""A configuration remains indexable after a transient description failure."""

import asyncio
from collections.abc import Sequence
from uuid import UUID

import pytest
from sqlalchemy import func, select

from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveRequest
from src.app.core.settings.solver import SolverSettings
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.models.widget import Widget
from src.app.models.widget_description import EMBEDDING_DIM
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_search_repository import WidgetSearchRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.solver.library.primitive_catalog import PrimitiveCatalogLoader
from src.app.services.solver.library.widget_library import WidgetLibrary
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator
from src.app.services.solver.resolver.degrading_resolver import DegradingResolver
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.llm_outputs import ConfigDraft, IntentCheck, WidgetDescriptionDraft
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.search.widget_search import WidgetSearch
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.observability.metrics_collector import RecordingMetricsCollector
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


class ConcurrentEmbeddings(EmbeddingServiceInterface):
    """Ensure both recovery attempts see the unindexed widget before either writes."""

    def __init__(self) -> None:
        self._barrier = asyncio.Barrier(2)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if len(texts) > 1:
            async with asyncio.timeout(5):
                await self._barrier.wait()
        return [[1.0] + [0.0] * (EMBEDDING_DIM - 1) for _ in texts]


async def test_resolution_recovers_index_once_after_description_timeout(
    session_factory: SessionFactory,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    _, _, part_id = part_ids
    async with session_factory() as session, session.begin():
        await PrimitiveRepository(session).upsert(
            primitive_id="chart",
            version="1",
            description="A plot of a measurement",
            modes=["watch"],
            params_schema={"type": "object", "properties": {"value": {"type": "number"}}, "required": ["value"]},
        )

    request = ResolveRequest(
        part_id=part_id,
        directive=MainPassDirective(ref="w1", kind="widget", intent="Show a measurement", source_span="100 ms"),
        locale="en",
    )
    library = WidgetLibrary(
        session_factory=session_factory,
        widget_repo=WidgetRepository,
        widget_desc_repo=WidgetDescriptionRepository,
        widget_usage_repo=WidgetUsageRepository,
        primitive_repo=PrimitiveRepository,
    )
    embeddings = ConcurrentEmbeddings()
    search = WidgetSearch(
        session_factory=session_factory,
        embeddings=embeddings,
        settings=SolverSettings(),
        metrics=RecordingMetricsCollector(),
        search_repo=WidgetSearchRepository,
        widget_repo=WidgetRepository,
        primitive_repo=PrimitiveRepository,
    )
    catalog = PrimitiveCatalogLoader(session_factory=session_factory, primitive_repo=PrimitiveRepository)

    def resolver(value: int, cheap: FakeLLMClient) -> DegradingResolver:
        draft = ConfigDraft(primitive_id="chart", mode="watch", params_json=f'{{"value": {value}}}', reason="Plot")
        return DegradingResolver(
            search=search,
            reranker=Reranker(cheap),
            assembler=ConfigAssembler(FakeLLMClient(structured=[draft]), catalog),
            validator=ConfigValidator(cheap, catalog),
            library=library,
            describer=Describer(cheap),
            embeddings=embeddings,
        )

    failing = resolver(100, FakeLLMClient(structured=[IntentCheck(matches=True), TimeoutError("One-off timeout")]))
    first = await failing.resolve(request)

    assert first.status == "ready"
    assert first.widget_id is not None
    assert [item.stage for item in first.degradations] == ["describe"]
    assert await search.search(request.directive.intent) == []

    description = WidgetDescriptionDraft(
        description="The chart displays the measured value in milliseconds.",
        paraphrases=["A measurement plot", "Duration in milliseconds", "Длительность в миллисекундах"],
    )
    cheap_one = FakeLLMClient(structured=[IntentCheck(matches=True), description])
    cheap_two = FakeLLMClient(structured=[IntentCheck(matches=True), description])
    retries = await asyncio.gather(resolver(104, cheap_one).resolve(request), resolver(104, cheap_two).resolve(request))

    for retry, cheap in zip(retries, (cheap_one, cheap_two), strict=True):
        assert retry.widget_id == first.widget_id
        assert retry.deduplicated
        assert not retry.degradations
        text = cheap.requests[1].messages[0].content
        assert isinstance(text, str)
        assert "{'value': 100}" in text

    async with session_factory() as session:
        descriptions = await WidgetDescriptionRepository(session).list_by_widget(first.widget_id)
        assert await session.scalar(select(func.count()).select_from(Widget)) == 1
        assert await session.scalar(select(func.count()).select_from(WidgetUsage)) == 1

    assert len(descriptions) == 4
    assert sum(not item.is_paraphrase for item in descriptions) == 1
    candidates = await search.search(request.directive.intent)
    assert candidates[0].widget_id == first.widget_id
