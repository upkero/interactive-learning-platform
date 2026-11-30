"""Unit tests of the part-context loader (story 2.7.1)."""

from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.image_draft import ImageDraft
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.contracts.documents.part_record import PartRecord
from src.app.contracts.documents.statuses import SourceType
from src.app.contracts.solver.main_pass import ReaderProfile
from src.app.services.solver.pipeline.context_loader import PartContextLoader
from tests.support.fakes.db.session import FakeSession
from tests.support.fakes.repositories.documents import (
    FakeDocumentPartRepository,
    FakeDocumentRepository,
    FakeImageRepository,
)
from tests.support.fakes.repositories.users import FakeUserRepository

pytestmark = pytest.mark.unit

_TOPIC_TREE = [
    {
        "id": "t1",
        "title": "Корень",
        "level": 1,
        "start": 0,
        "end": 100,
        "own_tokens": 10,
        "total_tokens": 20,
        "page": 3,
        "children": [
            {
                "id": "t2",
                "title": "Дочерняя тема",
                "level": 2,
                "start": 10,
                "end": 50,
                "own_tokens": 5,
                "total_tokens": 5,
            }
        ],
    }
]


async def _loader(
    *,
    topic_ids: list[str] | None = None,
    images: list[ImageDraft] | None = None,
    profile: dict[str, object] | None = None,
) -> tuple[PartContextLoader, PartRecord]:
    session = FakeSession()
    users = FakeUserRepository()
    documents = FakeDocumentRepository()
    parts = FakeDocumentPartRepository()
    image_repository = FakeImageRepository()
    user = await users.create(email="loader@example.com", password_hash="hash", locale="en")
    document = await documents.create(
        owner_id=user.id,
        title="Сети",
        source_type=SourceType.UPLOAD,
        object_key="documents/net.md",
        mime_type="text/markdown",
        size_bytes=10,
        checksum="c" * 64,
    )
    users.attach_document(document.id, user.id)
    await documents.set_topic_tree(document.id, _TOPIC_TREE)
    (part,) = await parts.add_many(
        document.id,
        [
            PartDraft(
                index=3,
                title="Часть",
                topic_ids=topic_ids if topic_ids is not None else ["t2"],
                source_markdown="## Текст",
                source_ranges=(PartSourceRange(0, 10, 18),),
                token_count=10,
                quota_period_start=None,
                profile=profile
                if profile is not None
                else {"level": "intermediate", "goal": "understand", "depth": "standard"},
            )
        ],
    )
    await image_repository.add_many(document.id, images or [])
    loader = PartContextLoader(
        session_factory=cast(async_sessionmaker[AsyncSession], lambda: session),
        parts_factory=lambda _: parts,
        documents_factory=lambda _: documents,
        images_factory=lambda _: image_repository,
        users_factory=lambda _: users,
    )
    return loader, part


async def test_loader_keeps_the_whole_outline_and_only_the_topics_of_the_part() -> None:
    loader, part = await _loader()

    context = await loader.load(part.id)

    assert len(context.outline) == 1
    assert context.outline[0].id == "t1"
    assert [node.id for node in context.outline[0].children] == ["t2"]
    assert [node.id for node in context.topics] == ["t2"]


async def test_loader_aliases_only_the_images_of_the_part_topics() -> None:
    loader, part = await _loader(
        images=[
            ImageDraft(object_key="images/root.png", width=10, height=10, caption="Корень", topic_id="t1"),
            ImageDraft(object_key="images/child.png", width=20, height=20, caption="Дитя", topic_id="t2"),
        ]
    )

    context = await loader.load(part.id)

    assert len(context.images) == 1
    assert context.images[0].alias == "img_1"
    assert context.images[0].caption == "Дитя"


async def test_loader_falls_back_to_all_images_when_the_document_has_no_topics() -> None:
    loader, part = await _loader(
        images=[
            ImageDraft(object_key="images/one.png", width=10, height=10, caption="Раз"),
            ImageDraft(object_key="images/two.png", width=10, height=10, caption="Два"),
        ]
    )

    context = await loader.load(part.id)

    assert [image.alias for image in context.images] == ["img_1", "img_2"]


async def test_loader_reads_the_profile_the_locale_and_the_part_number() -> None:
    loader, part = await _loader()

    context = await loader.load(part.id)

    assert context.reader_profile == ReaderProfile(level="intermediate", goal="understand", depth="standard")
    assert context.locale == "en"
    assert context.part_number == 4
    assert context.title == "Часть"
    assert context.source_markdown == "## Текст"
    assert context.to_main_pass_input().source_ranges == part.source_ranges == (PartSourceRange(0, 10, 18),)
    assert context.document_title == "Сети"


async def test_loader_reports_a_missing_part() -> None:
    loader, _ = await _loader()

    with pytest.raises(RuntimeError, match="not found"):
        await loader.load(uuid4())


async def test_loader_reports_an_invalid_reader_profile() -> None:
    loader, part = await _loader(profile={"level": "wizard"})

    with pytest.raises(RuntimeError, match="invalid reader profile"):
        await loader.load(part.id)
