"""Non-finite parameters never reach JSONB through widget resolution."""

from collections.abc import Sequence
from uuid import UUID

import pytest
from sqlalchemy import select

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveRequest
from src.app.contracts.widgets import WidgetKind
from src.app.interfaces.embeddings.embedding_service import EmbeddingServiceInterface
from src.app.models.widget_description import EMBEDDING_DIM
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.services.solver.resolver.llm_outputs import (
    CodeAdaptDraft,
    ConfigDraft,
    IntentCheck,
    RerankVerdict,
    WidgetDescriptionDraft,
)
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration

_VECTOR = [1.0] + [0.0] * (EMBEDDING_DIM - 1)


class ControlEmbeddings(EmbeddingServiceInterface):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [_VECTOR for _ in texts]


@pytest.mark.parametrize("number", ["NaN", "-Infinity", "1e400"])
async def test_resolver_rejects_non_finite_adaptation_and_repairs_configuration(
    part_ids: tuple[UUID, UUID, UUID],
    session_factory: SessionFactory,
    container: ApplicationContainer,
    monkeypatch: pytest.MonkeyPatch,
    number: str,
) -> None:
    _, _, part_id = part_ids
    async with session_factory() as session, session.begin():
        await PrimitiveRepository(session).upsert(
            primitive_id="chart",
            version="1",
            description="A chart of measurements",
            modes=["watch"],
            params_schema={"type": "object", "properties": {"values": {"type": "array"}}, "required": ["values"]},
        )
        code = await WidgetRepository(session).create(
            kind=WidgetKind.CODE,
            mode="watch",
            params={"values": [100]},
            source_tsx="export default function Chart() { return null }",
            compiled_js="export default function Chart() { return null }",
        )
        await WidgetDescriptionRepository(session).create(
            widget_id=code.id, text="Chart of measurements", is_paraphrase=False, embedding=_VECTOR
        )

    invalid = f'{{"values": [{{"value": {number}}}]}}'
    main = FakeLLMClient(
        structured=[
            CodeAdaptDraft(params_json=invalid),
            ConfigDraft(primitive_id="chart", mode="watch", params_json=invalid, reason="Draft"),
            ConfigDraft(primitive_id="chart", mode="watch", params_json='{"values": [104]}', reason="Repaired"),
        ]
    )
    cheap = FakeLLMClient(
        structured=[
            RerankVerdict(choice="c1", fits_as_is=False, reason="Needs the new values"),
            IntentCheck(matches=True),
            WidgetDescriptionDraft(
                description="The learner sees a chart of the input measurements.",
                paraphrases=["A measurement chart", "A plot of the numbers", "График измерений"],
            ),
        ]
    )
    monkeypatch.setitem(container.__dict__, "session_factory", session_factory)
    monkeypatch.setitem(container.__dict__, "main_llm", main)
    monkeypatch.setitem(container.__dict__, "cheap_llm", cheap)
    monkeypatch.setitem(container.__dict__, "embedding_service", ControlEmbeddings())

    outcome = await container.widget_resolver.resolve(
        ResolveRequest(
            part_id=part_id,
            directive=MainPassDirective(ref="w1", kind="widget", intent="Show a measurement", source_span="104 ms"),
        )
    )

    assert outcome.decision == "configured"
    assert outcome.widget_id != code.id
    assert outcome.degradations == ()
    assert [item.purpose for item in main.requests] == ["config_build", "config_build", "config_fix"]
    assert [item.purpose for item in cheap.requests] == ["rerank", "config_check", "describe"]
    async with session_factory() as session:
        stored = (
            await session.scalars(
                select(WidgetUsage).where(WidgetUsage.part_id == part_id, WidgetUsage.directive_ref == "w1")
            )
        ).one()
        assert stored.widget_id == outcome.widget_id
        assert stored.params == {"values": [104]}
