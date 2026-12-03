"""The current resolver search and published part query across a merge."""

from collections.abc import Sequence
from typing import cast
from uuid import UUID

import pytest

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.statuses import MaterialRole, PartStatus
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.resolve import ResolveRequest
from src.app.contracts.widgets import UsageStatus, WidgetKind, WidgetStatus, WidgetUsageDraft
from src.app.models.document_part import DocumentPart
from src.app.models.widget_description import EMBEDDING_DIM
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.user_material_repository import UserMaterialRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.solver.library.prompts import MergeDecision, MergeGroup
from src.app.services.solver.resolver.llm_outputs import RerankVerdict
from tests.support.fakes.llm.llm_client import FakeLLMClient
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient
from tests.support.library.normalization_helpers import DynamicFakeLLMClient, _run_normalizer
from tests.support.types import SessionFactory

pytestmark = pytest.mark.integration

_CANONICAL_VECTOR = [1.0, 0.0] + [0.0] * (EMBEDDING_DIM - 2)
_DUPLICATE_VECTOR = [0.98, 0.2] + [0.0] * (EMBEDDING_DIM - 2)


class _DuplicateIntentEmbedding:
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [_DUPLICATE_VECTOR for _ in texts]


@pytest.mark.parametrize("kind", [WidgetKind.CONFIG, WidgetKind.CODE])
async def test_c2_after_merge_widget_gone_from_search_but_page_renders(
    kind: WidgetKind,
    part_ids: tuple[UUID, UUID, UUID],
    session_factory: SessionFactory,
    container: ApplicationContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, document_id, part_id = part_ids
    is_config = kind is WidgetKind.CONFIG
    mode = "single" if is_config else "steps"
    primitive_id = "key-terms" if is_config else None
    canonical_params = {"values": [1, 2]}
    duplicate_params = {"values": [3, 4]}
    usage_params = {"values": [7, 8]}
    duplicate_code = "export default function Duplicate() { return null }"

    async with session_factory() as session, session.begin():
        if primitive_id is not None:
            await PrimitiveRepository(session).upsert(
                primitive_id=primitive_id, version="1", description="Key terms", modes=[mode], params_schema={}
            )
        widgets = WidgetRepository(session)
        canonical = await widgets.create(
            kind=kind,
            primitive_id=primitive_id,
            mode=mode,
            params=canonical_params,
            source_tsx=None if is_config else "export default function Canonical() { return null }",
            compiled_js=None if is_config else "export default function Canonical() { return null }",
        )
        duplicate = await widgets.create(
            kind=kind,
            primitive_id=primitive_id,
            mode=mode,
            params=duplicate_params,
            source_tsx=None if is_config else duplicate_code,
            compiled_js=None if is_config else duplicate_code,
            labels=None if is_config else {"title": "Published label"},
        )
        descriptions = WidgetDescriptionRepository(session)
        await descriptions.create(
            widget_id=canonical.id, text="Canonical intent", is_paraphrase=False, embedding=_CANONICAL_VECTOR
        )
        await descriptions.create(
            widget_id=duplicate.id, text="Duplicate intent", is_paraphrase=False, embedding=_DUPLICATE_VECTOR
        )
        await UserMaterialRepository(session).create(user_id=user_id, document_id=document_id, role=MaterialRole.OWNER)
        await WidgetUsageRepository(session).add_many(
            part_id,
            [
                WidgetUsageDraft(directive_ref="w1", position=0, widget_id=canonical.id, status=UsageStatus.READY),
                WidgetUsageDraft(directive_ref="w2", position=1, widget_id=canonical.id, status=UsageStatus.READY),
                WidgetUsageDraft(
                    directive_ref="published",
                    position=2,
                    widget_id=duplicate.id,
                    params=None if is_config else usage_params,
                    status=UsageStatus.READY,
                ),
            ],
        )
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        part.status = PartStatus.PUBLISHED.value
        part.content = {
            "markdown": "Existing published page",
            "widgets": {"published": {"kind": kind.value, "status": "ready", "widget_id": str(duplicate.id)}},
        }

    monkeypatch.setitem(container.__dict__, "session_factory", session_factory)
    monkeypatch.setitem(container.__dict__, "embedding_service", _DuplicateIntentEmbedding())
    monkeypatch.setitem(container.__dict__, "object_storage", FakeObjectStorageClient())
    search = container.widget_search
    part_query = container.part_query_service

    matches_before = await search.search("Duplicate intent")
    assert {item.widget_id for item in matches_before} == {canonical.id, duplicate.id}
    page_before = await part_query.get(user_id=user_id, part_id=part_id)
    assert page_before.content is not None
    slots = cast(dict[str, dict[str, object]], page_before.content["widgets"])
    published = slots["published"]
    assert published["widget_id"] == str(duplicate.id)
    assert published["mode"] == mode
    assert published["params"] == (duplicate_params if is_config else usage_params)
    if is_config:
        assert published["primitive_id"] == primitive_id
    else:
        assert published["compiled_js"] == duplicate_code
        assert published["labels"] == {"title": "Published label"}

    decision = MergeDecision(
        groups=[MergeGroup(widget_ids=[str(canonical.id), str(duplicate.id)], reason="Same interaction")],
        rejected_ids=[],
    )
    llm = DynamicFakeLLMClient()
    llm.set_response_factory(lambda _: decision)
    report, _, _ = await _run_normalizer(session_factory, dry_run=False, llm=llm)
    assert report.merged == report.planned_merged == 1

    matches_after = await search.search("Duplicate intent")
    assert [(item.widget_id, item.description, item.matched_text) for item in matches_after] == [
        (canonical.id, "Canonical intent", "Duplicate intent")
    ]
    async with session_factory() as session:
        merged = await WidgetRepository(session).get(duplicate.id)
        assert merged is not None
        assert merged.status is WidgetStatus.MERGED
        assert merged.canonical_id == canonical.id

    cheap = FakeLLMClient(structured=[RerankVerdict(choice="c1", fits_as_is=True, reason="Fits")])
    monkeypatch.setitem(container.__dict__, "cheap_llm", cheap)
    monkeypatch.setitem(container.__dict__, "main_llm", FakeLLMClient())
    monkeypatch.setitem(container.__dict__, "code_description_llm", None)
    outcome = await container.widget_resolver.resolve(
        ResolveRequest(
            part_id=part_id,
            directive=MainPassDirective(ref="w3", kind="widget", intent="Duplicate intent", source_span="Same content"),
        )
    )
    assert (outcome.decision, outcome.widget_id, outcome.degradations) == ("reused", canonical.id, ())
    assert [request.purpose for request in cheap.requests] == ["rerank"]

    page_after = await part_query.get(user_id=user_id, part_id=part_id)
    assert page_after.content == page_before.content
