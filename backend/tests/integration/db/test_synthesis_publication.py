"""The container wires synthesis and publishes render data for each code-widget usage."""

import json
from collections.abc import Iterator, Sequence
from dataclasses import replace
from uuid import UUID

import pytest
from pydantic import JsonValue
from sqlalchemy import func, select

from src.app.api.v1.routers.parts import get_part
from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents import MaterialRole, PartStatus
from src.app.contracts.llm.image_part import ImagePart
from src.app.contracts.sandbox.run import SandboxRunResult
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveRequest
from src.app.core.settings.solver import get_solver_settings
from src.app.exceptions.llm import LLMOutputTruncatedError
from src.app.exceptions.sandbox import SandboxUnavailableError
from src.app.models.widget import Widget
from src.app.models.widget_description import EMBEDDING_DIM
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.user_material_repository import UserMaterialRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.schemas.parts import CodeWidget
from src.app.services.solver.codegen.schemas import JudgeVerdict
from src.app.services.solver.resolver.llm_outputs import CodeAdaptDraft, RerankVerdict, WidgetDescriptionDraft
from tests.support.fakes.codegen import create_valid_widget
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.sandbox.sandbox import FakeSandbox
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration


class FixedEmbeddings:
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (EMBEDDING_DIM - 1) for _ in texts]


def _request(part_id: UUID) -> ResolveRequest:
    return ResolveRequest(
        part_id=part_id,
        directive=MainPassDirective(
            ref="w1",
            kind="widget",
            intent="Show the measured value",
            source_span="Measured value: 10",
            mode_hint="watch",
        ),
        locale="en",
    )


@pytest.fixture(autouse=True)
def _clear_solver_settings() -> Iterator[None]:
    get_solver_settings.cache_clear()
    yield
    get_solver_settings.cache_clear()


def _inject(
    monkeypatch: pytest.MonkeyPatch,
    container: ApplicationContainer,
    sandbox: FakeSandbox,
    main: FakeLLMClient,
    cheap: FakeLLMClient,
) -> None:
    monkeypatch.setitem(container.__dict__, "main_llm", main)
    monkeypatch.setitem(container.__dict__, "cheap_llm", cheap)
    monkeypatch.setitem(container.__dict__, "sandbox", sandbox)
    monkeypatch.setitem(container.__dict__, "embedding_service", FixedEmbeddings())
    monkeypatch.setitem(container.__dict__, "object_storage", FakeObjectStorageClient())


async def test_accepted_widget_and_reuse_publish_the_render_inputs(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: SessionFactory,
    container: ApplicationContainer,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    user_id, document_id, part_id = part_ids
    monkeypatch.setenv("SOLVER_SYNTH_ENABLED", "true")
    draft = create_valid_widget()
    accepted = JudgeVerdict(accept=True, issues=[])
    reused_params = {**draft.usage_params, "values": 20}
    main = FakeLLMClient(structured=[draft, accepted, CodeAdaptDraft(params_json=json.dumps(reused_params))])
    cheap = FakeLLMClient(
        structured=[
            WidgetDescriptionDraft(
                description="A chart displaying the measured value as an interactive chart.",
                paraphrases=["The measured value", "An interactive chart", "Измеренное значение"],
            ),
            RerankVerdict(choice="c1", fits_as_is=False, reason="Same chart"),
        ]
    )
    compiled_js = "export default function Widget() { return null; }"
    sandbox = FakeSandbox(
        [SandboxRunResult(ok=True, compiled_js=compiled_js, screenshots_png_base64=("light-1", "light-2", "dark-1"))]
    )
    _inject(monkeypatch, container, sandbox, main, cheap)

    request = _request(part_id)
    first = await container.widget_resolver.resolve(request)
    assert first.decision == "generated"
    assert first.widget_id is not None
    second = await container.widget_resolver.resolve(
        replace(request, directive=replace(request.directive, ref="w2", source_span="Measured value: 20"))
    )
    assert second.decision == "reused"
    assert second.widget_id == first.widget_id
    assert second.params == reused_params
    assert sandbox.request_count == 1
    render = sandbox.requests[0]
    describe_content = cheap.requests[0].messages[0].content
    assert isinstance(describe_content, tuple)
    assert any(isinstance(item, ImagePart) and item.data_base64 == "light-1" for item in describe_content)

    async with session_factory() as session, session.begin():
        widget = await WidgetRepository(session).get(first.widget_id)
        assert widget is not None and widget.labels == render.labels
        descriptions = await WidgetDescriptionRepository(session).list_by_widget(first.widget_id)
        assert len(descriptions) == 4
        await UserMaterialRepository(session).create(user_id=user_id, document_id=document_id, role=MaterialRole.OWNER)
        user = await UserRepository(session).get(user_id)
        assert user is not None
        slot: dict[str, JsonValue] = {
            "status": "ready",
            "kind": "code",
            "title": "Measurement",
            "widget_id": str(first.widget_id),
        }
        assert await DocumentPartRepository(session).transition(
            part_id,
            frozenset({PartStatus.QUEUED}),
            PartStatus.PUBLISHED,
            content={"title": "Page", "markdown": "Measured values", "widgets": {"w1": slot, "w2": slot}},
        )

    response = await get_part(part_id, user, container.part_query_service)
    assert response.content is not None
    original, reused = response.content.widgets["w1"], response.content.widgets["w2"]
    assert isinstance(original, CodeWidget) and isinstance(reused, CodeWidget)
    assert original.compiled_js == reused.compiled_js == compiled_js
    assert original.labels == reused.labels == render.labels
    assert original.mode == reused.mode == render.mode
    assert original.params == render.param_sets[0]
    assert reused.params == reused_params


@pytest.mark.parametrize("enabled", [False, True])
async def test_container_falls_back_with_synthesis_disabled_or_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: SessionFactory,
    container: ApplicationContainer,
    part_ids: tuple[UUID, UUID, UUID],
    enabled: bool,
) -> None:
    _, _, part_id = part_ids
    monkeypatch.setenv("SOLVER_SYNTH_ENABLED", str(enabled).lower())
    sandbox = FakeSandbox([SandboxUnavailableError("Unavailable")])
    main = FakeLLMClient(structured=[create_valid_widget()] if enabled else [])
    _inject(monkeypatch, container, sandbox, main, FakeLLMClient())

    outcome = await container.widget_resolver.resolve(_request(part_id))
    assert outcome.decision == "fallback"
    assert outcome.params == {"fallback": "text"}
    assert sandbox.request_count == int(enabled)
    assert [item.stage for item in outcome.degradations] == (["synthesize"] if enabled else [])
    assert [item.reason for item in outcome.degradations] == (["SandboxUnavailableError"] if enabled else [])
    assert ("code_generator" in container.__dict__) is enabled

    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Widget)) == 0
        assert await WidgetUsageRepository(session).list_ready_for_part(part_id) == []


async def test_exhausted_judge_retries_fall_back_without_publishing_code(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: SessionFactory,
    container: ApplicationContainer,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    _, _, part_id = part_ids
    monkeypatch.setenv("SOLVER_SYNTH_ENABLED", "true")
    main = FakeLLMClient(
        structured=[create_valid_widget(), *[LLMOutputTruncatedError("incomplete verdict") for _ in range(3)]]
    )
    sandbox = FakeSandbox(
        [SandboxRunResult(ok=True, compiled_js="widget", screenshots_png_base64=("light-1", "light-2", "dark-1"))]
    )
    cheap = FakeLLMClient()
    _inject(monkeypatch, container, sandbox, main, cheap)

    outcome = await container.widget_resolver.resolve(_request(part_id))

    assert outcome.decision == "fallback"
    assert outcome.params == {"fallback": "text"}
    assert sandbox.request_count == 1
    assert [request.purpose for request in main.requests] == ["codegen", "judge", "judge", "judge"]
    assert not cheap.requests
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Widget)) == 0
        assert await WidgetUsageRepository(session).list_ready_for_part(part_id) == []
