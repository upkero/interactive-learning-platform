"""Part access and safe public content."""

import json
from dataclasses import replace
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents import ImageDraft, MaterialRole, PartDraft, PartStatus
from src.app.contracts.widgets import WidgetKind
from src.app.core.fixtures import PUBLISHED_PART_FIXTURE
from src.app.exceptions.documents import PartNotFoundError
from src.app.schemas.parts import PartContentOut
from src.app.services.documents.part_query_service import _PUBLIC_CONTENT_FIELDS, PartQueryService
from tests.support.fakes.db.session import FakeSession
from tests.support.fakes.repositories.documents import (
    FakeDocumentPartRepository,
    FakeImageRepository,
    FakeUserMaterialRepository,
)
from tests.support.fakes.repositories.widgets import FakeWidgetRepository, FakeWidgetUsageRepository
from tests.support.fakes.storage.object_storage_client import FakeObjectStorageClient

pytestmark = pytest.mark.unit


def test_public_content_allowlist_matches_http_schema() -> None:
    assert set(PartContentOut.model_fields) == _PUBLIC_CONTENT_FIELDS


def test_seed_public_content_cannot_contain_answer_keys() -> None:
    fixture = PUBLISHED_PART_FIXTURE
    content = json.loads(fixture.read_text())["content"]
    with pytest.raises(ValueError):
        PartContentOut.model_validate(content)
    content.pop("answer_keys")
    assert "answer_keys" not in PartContentOut.model_validate(content).model_dump()


def _service(
    *,
    parts: FakeDocumentPartRepository,
    images: FakeImageRepository,
    materials: FakeUserMaterialRepository,
    widgets: FakeWidgetRepository,
    storage: FakeObjectStorageClient,
) -> PartQueryService:
    session = FakeSession()
    factory = cast(async_sessionmaker[AsyncSession], lambda: session)
    return PartQueryService(
        session_factory=factory,
        parts=lambda _: parts,
        materials=lambda _: materials,
        images=lambda _: images,
        widgets=lambda _: widgets,
        usages=lambda _: FakeWidgetUsageRepository(),
        storage=storage,
    )


async def test_part_content_is_safe_and_resolves_three_directives() -> None:
    user, doc = uuid4(), uuid4()
    parts, images, materials, widgets = (
        FakeDocumentPartRepository(),
        FakeImageRepository(),
        FakeUserMaterialRepository(),
        FakeWidgetRepository(),
    )
    await materials.create(user_id=user, document_id=doc, role=MaterialRole.SHARED)
    (image,) = await images.add_many(doc, [ImageDraft(object_key="img.png", width=100, height=100)])
    (foreign,) = await images.add_many(uuid4(), [ImageDraft(object_key="other.png", width=100, height=100)])
    (opaque,) = await images.add_many(doc, [ImageDraft(object_key="opaque.png", width=100, height=100)])
    code = await widgets.create(
        kind=WidgetKind.CODE, compiled_js="export default 1", params={"image_id": str(image.id)}
    )
    config = await widgets.create(
        kind=WidgetKind.CONFIG,
        primitive_id="graph",
        mode="default",
        params={"x": 1, "attachment": {"image_id": str(opaque.id)}},
    )
    (part,) = await parts.add_many(
        doc,
        [PartDraft(index=0, title="Page", topic_ids=[], source_markdown="x", token_count=1, quota_period_start=None)],
    )
    storage = FakeObjectStorageClient()
    original: dict[str, Any] = {
        "schema_version": 1,
        "title": "Page",
        "markdown": "text",
        "images": {
            "img": {"image_id": str(image.id)},
            "foreign": {"image_id": str(foreign.id), "url": "https://expired.invalid/other.png"},
        },
        "widgets": {
            "w1": {
                "status": "ready",
                "kind": "code",
                "title": "Code",
                "widget_id": str(code.id),
                "labels": {"title": "Published label"},
            },
            "w2": {"status": "ready", "kind": "config", "title": "Config", "widget_id": str(config.id)},
            "w3": {
                "status": "fallback",
                "title": "Image only",
                "fallback": {"type": "image", "image_id": str(image.id)},
            },
            "w4": {
                "status": "pending",
                "title": "Foreign fallback",
                "fallback": {
                    "type": "image",
                    "image_id": str(foreign.id),
                    "url": "https://expired.invalid/other.png",
                },
            },
        },
        "quizzes": [
            {
                "key": "q",
                "ref": "q1",
                "type": "single_choice",
                "prompt": "Question",
                "options": [{"id": "a", "text": "A", "is_correct": True}],
            }
        ],
        "answer_keys": {"q": {"correct_id": "a", "explanation": "secret"}},
        "private_pipeline_detail": "must not reach callers",
        "sections": [
            {
                "title": "Unmatched",
                "anchor": "unmatched",
                "topic_id": None,
                "source_span": None,
                "page": None,
            }
        ],
    }
    parts._parts[part.id] = replace(part, status=PartStatus.PUBLISHED, content=original)
    service = _service(
        parts=parts,
        images=images,
        materials=materials,
        widgets=widgets,
        storage=storage,
    )
    details = await service.get(user_id=user, part_id=part.id)
    assert details.content is not None
    public = PartContentOut.model_validate(details.content).model_dump()
    assert public["images"]["img"]["url"].startswith("http://storage.local/images/img.png")
    assert public["widgets"]["w3"]["fallback"] == {
        "type": "image",
        "image_id": str(image.id),
        "url": public["images"]["img"]["url"],
    }
    assert "url" not in original["widgets"]["w3"]["fallback"]
    assert public["images"]["foreign"]["url"] is None
    assert public["widgets"]["w4"]["fallback"]["url"] is None
    assert original["widgets"]["w4"]["fallback"]["url"] == "https://expired.invalid/other.png"
    assert storage.presign_get_url_calls == [("images", image.object_key, None)]
    assert public["widgets"]["w1"]["compiled_js"] == "export default 1"
    assert public["widgets"]["w1"]["params"] == {"image_id": str(image.id)}
    assert public["widgets"]["w1"]["labels"] == {"title": "Published label"}
    assert public["widgets"]["w2"]["primitive_id"] == "graph"
    assert public["widgets"]["w2"]["params"]["attachment"] == {"image_id": str(opaque.id)}
    assert public["quizzes"][0]["options"] == [{"id": "a", "text": "A"}]
    assert "answer_keys" not in public
    assert public["sections"][0]["topic_id"] is None
    assert public["sections"][0]["source_span"] is None
    assert "private_pipeline_detail" not in details.content
    assert original["answer_keys"]["q"]["correct_id"] == "a"
    with pytest.raises(PartNotFoundError):
        await service.get(user_id=uuid4(), part_id=part.id)


async def test_unpublished_part_has_no_content() -> None:
    user, doc = uuid4(), uuid4()
    parts, images, materials = FakeDocumentPartRepository(), FakeImageRepository(), FakeUserMaterialRepository()
    await materials.create(user_id=user, document_id=doc, role=MaterialRole.OWNER)
    (part,) = await parts.add_many(
        doc,
        [PartDraft(index=0, title="Page", topic_ids=[], source_markdown="x", token_count=1, quota_period_start=None)],
    )
    service = _service(
        parts=parts,
        images=images,
        materials=materials,
        widgets=FakeWidgetRepository(),
        storage=FakeObjectStorageClient(),
    )
    assert (await service.get(user_id=user, part_id=part.id)).content is None


async def test_the_stored_widget_kind_decides_the_shape_of_the_slot() -> None:
    user, doc = uuid4(), uuid4()
    parts, images, materials, widgets = (
        FakeDocumentPartRepository(),
        FakeImageRepository(),
        FakeUserMaterialRepository(),
        FakeWidgetRepository(),
    )
    await materials.create(user_id=user, document_id=doc, role=MaterialRole.SHARED)
    code = await widgets.create(kind=WidgetKind.CODE, source_tsx="export default 1", compiled_js="export default 1")
    (part,) = await parts.add_many(
        doc,
        [PartDraft(index=0, title="Page", topic_ids=[], source_markdown="x", token_count=1, quota_period_start=None)],
    )
    # The slot claims a config widget, but the stored widget is a code one.
    original: dict[str, Any] = {
        "schema_version": 1,
        "title": "Page",
        "markdown": "text",
        "widgets": {
            "w1": {
                "status": "ready",
                "kind": "config",
                "title": "Code",
                "widget_id": str(code.id),
                "primitive_id": "graph",
                "mode": "default",
                "params": {"x": 1},
            }
        },
        "quizzes": [],
    }
    parts._parts[part.id] = replace(part, status=PartStatus.PUBLISHED, content=original)
    service = _service(
        parts=parts,
        images=images,
        materials=materials,
        widgets=widgets,
        storage=FakeObjectStorageClient(),
    )

    details = await service.get(user_id=user, part_id=part.id)

    assert details.content is not None
    public = PartContentOut.model_validate(details.content).model_dump()
    assert public["widgets"]["w1"]["kind"] == "code"
    assert public["widgets"]["w1"]["compiled_js"] == "export default 1"
    assert "primitive_id" not in public["widgets"]["w1"]
    assert public["widgets"]["w1"]["params"] == {"x": 1}
