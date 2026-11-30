"""A part with several widgets and quizzes walks the whole pipeline.

The acceptance of story 2.7 asks for a part with three widgets and two
quizzes: the stages run in order, the events of the part reach the stream
of the document, the keys of the quizzes stay stable, a dropped quiz
disappears from the page and the quota of the part is charged once.
"""

import hashlib
import json
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.api.v1.middleware.rate_limit import limiter
from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents import MaterialRole, PartDraft, PartStatus, SourceType
from src.app.contracts.pipeline.outcomes import QuizOutcome
from src.app.contracts.progress.stream import stream_key
from src.app.contracts.quota import LedgerOp
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.widgets import UsageStatus, WidgetKind
from src.app.core.clock import SystemClock
from src.app.core.settings.pipeline import PipelineSettings
from src.app.core.settings.progress import ProgressSettings
from src.app.interfaces.services.generation_progress import GenerationProgressNotifier
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.widget_usage import WidgetUsage
from src.app.observability.progress_notifier import RedisProgressNotifier
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.generation_progress_repository import GenerationProgressRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.user_material_repository import UserMaterialRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.quota.period import current_period
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.pipeline.context_loader import PartContextLoader
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.main import create_app
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fixtures.pipeline import (
    FakeMainPass,
    FakeQuizGenerator,
    FakeWidgetResolver,
    build_main_pass_result,
    quiz_directive,
    ready_widget,
    widget_directive,
)

pytestmark = pytest.mark.integration

PROFILE = {"level": "intermediate", "goal": "understand", "depth": "standard"}

QUIZ_PUBLIC: dict[str, JsonValue] = {
    "type": "single_choice",
    "prompt": "Что такое ACK?",
    "options": [{"id": "a", "text": "Подтверждение"}],
}
QUIZ_ANSWER: dict[str, JsonValue] = {
    "correct_id": "a",
    "explanation": "ACK подтверждает сегмент.",
    "why_wrong": {},
}

MARKDOWN = (
    '## Part\n\n::widget{ref="w1"}\n\n::widget{ref="w2"}\n\n::widget{ref="w3"}\n\n::quiz{ref="q1"}\n\n::quiz{ref="q2"}'
)


@pytest.fixture
async def progress_redis() -> AsyncIterator[Redis]:
    """The isolated Redis database that carries the progress streams."""
    url = os.environ.get("REDIS_PROGRESS_URL")
    if not url:
        if os.environ.get("CI"):
            pytest.fail("REDIS_PROGRESS_URL must point to isolated Redis in CI")
        pytest.skip("Set REDIS_PROGRESS_URL to an isolated Redis database")
    client = Redis.from_url(url)
    try:
        await client.ping()
        yield client
    finally:
        await client.aclose()


@pytest.fixture
def client() -> Iterator[TestClient]:
    limiter.reset()
    with TestClient(create_app(), raise_server_exceptions=False) as instance:
        yield instance


async def _widget(session_factory: async_sessionmaker[AsyncSession]) -> UUID:
    """A stored widget: the usage table references it by a foreign key."""
    async with session_factory() as session, session.begin():
        record = await WidgetRepository(session).create(
            kind=WidgetKind.CODE,
            source_tsx="export default () => null;",
            compiled_js="export default () => null;",
        )
    return record.id


async def _chain(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    email: str,
) -> tuple[UUID, UUID, UUID]:
    """Create a document with one queued part that the given user owns."""
    async with session_factory() as session, session.begin():
        owner = await UserRepository(session).create(
            email=email,
            password_hash="hash",
            monthly_limit=20,
        )
        document = await DocumentRepository(session).create(
            owner_id=owner.id,
            title="Many directives document",
            source_type=SourceType.UPLOAD,
            object_key="docs/many.md",
            mime_type="text/markdown",
            size_bytes=10,
            checksum="c" * 64,
        )
        await UserMaterialRepository(session).create(
            user_id=owner.id,
            document_id=document.id,
            role=MaterialRole.OWNER,
        )
        (part,) = await DocumentPartRepository(session).add_many(
            document.id,
            [
                PartDraft(
                    index=0,
                    title="Part",
                    topic_ids=[],
                    source_markdown="# part",
                    token_count=1,
                    quota_period_start=current_period(SystemClock().today(), None).start,
                    profile=PROFILE,
                )
            ],
        )
    return owner.id, document.id, part.id


def _directives() -> list[MainPassDirective]:
    """Three widgets with different intents and two quizzes."""
    return [
        widget_directive("w1", intent="Тройное рукопожатие"),
        widget_directive("w2", intent="Схема сообщений"),
        widget_directive("w3", intent="Окно TCP"),
        quiz_directive("q1"),
        quiz_directive("q2"),
    ]


def _pipeline(
    session_factory: async_sessionmaker[AsyncSession],
    ledger: QuotaLedger,
    *,
    notifier: GenerationProgressNotifier,
    dispatcher: FakeTaskDispatcher,
    widget_ids: dict[str, UUID],
    quiz_outcomes: dict[str, QuizOutcome],
    quiz_errors: tuple[str, ...] = (),
) -> ProcessingPipeline:
    publisher = PartPublisher(
        outbox=GenerationProgressRepository,
        documents_factory=DocumentRepository,
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        ledger=ledger,
    )
    directives = _directives()
    return ProcessingPipeline(
        outbox=GenerationProgressRepository,
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        notifier=notifier,
        notifications=FakeDocumentNotifications(),
        dispatcher=dispatcher,
        main_pass=FakeMainPass(build_main_pass_result(directives, markdown=MARKDOWN)),
        widget_resolver=FakeWidgetResolver(
            {
                directive.ref: ready_widget(directive, widget_id=widget_ids[directive.ref])
                for directive in directives
                if directive.kind == "widget"
            }
        ),
        quiz_generator=FakeQuizGenerator(quiz_outcomes, errors=quiz_errors),
        page_assembler=PageAssembler(),
        publisher=publisher,
        context_loader=PartContextLoader(
            session_factory=session_factory,
            parts_factory=DocumentPartRepository,
            documents_factory=DocumentRepository,
            images_factory=ImageRepository,
            users_factory=UserRepository,
        ),
        settings=PipelineSettings(widget_deadline_seconds=255, max_concurrency=4),
    )


async def _events(redis: Redis, document_id: UUID) -> list[dict[str, Any]]:
    """Every payload published to the progress stream of the document."""
    entries = await redis.xrange(stream_key(document_id))
    payloads: list[dict[str, Any]] = []
    for _, fields in entries:
        raw = fields.get(b"data")
        if raw is None:
            continue
        payload: dict[str, Any] = json.loads(raw.decode())
        payloads.append(payload)
    return payloads


def _key(part_id: UUID, index: int) -> str:
    """The stable key of the quiz with the given index among the quizzes."""
    return hashlib.sha1(f"{part_id}{index}".encode()).hexdigest()[:12]


async def test_part_with_three_widgets_and_two_quizzes_is_published(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    progress_redis: Redis,
) -> None:
    user_id, document_id, part_id = await _chain(
        session_factory,
        email="many-directives@grasp.test",
    )
    widget_ids = {"w1": await _widget(session_factory), "w2": await _widget(session_factory)}
    widget_ids["w3"] = await _widget(session_factory)
    ledger = container.quota_ledger
    notifier = RedisProgressNotifier(progress_redis, ProgressSettings())
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=notifier,
        dispatcher=dispatcher,
        widget_ids=widget_ids,
        quiz_outcomes={
            "q1": QuizOutcome.ready(directive_ref="q1", public=QUIZ_PUBLIC, answer=QUIZ_ANSWER),
            "q2": QuizOutcome.ready(directive_ref="q2", public=QUIZ_PUBLIC, answer=QUIZ_ANSWER),
        },
    )
    await progress_redis.delete(stream_key(document_id))

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)

    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert part.status == PartStatus.PUBLISHED.value
        assert part.content is not None

        slots = part.content["widgets"]
        assert isinstance(slots, dict)
        assert sorted(slots) == ["w1", "w2", "w3"]
        for ref, widget_id in widget_ids.items():
            assert slots[ref]["status"] == "ready"
            assert slots[ref]["widget_id"] == str(widget_id)

        quizzes = part.content["quizzes"]
        assert isinstance(quizzes, list)
        assert [quiz["ref"] for quiz in quizzes] == ["q1", "q2"]
        assert [quiz["key"] for quiz in quizzes] == [_key(part_id, 0), _key(part_id, 1)]
        assert part.content["answer_keys"] == {
            _key(part_id, 0): QUIZ_ANSWER,
            _key(part_id, 1): QUIZ_ANSWER,
        }

        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert [row.status for row in usages] == [UsageStatus.READY.value] * 3

        entries = (
            await session.scalars(
                select(GenerationLedger).where(GenerationLedger.part_id == part_id).order_by(GenerationLedger.id)
            )
        ).all()
        assert [entry.op for entry in entries] == [LedgerOp.CHARGE.value]

    payloads = await _events(progress_redis, document_id)
    stages = [(payload["type"], payload.get("stage")) for payload in payloads]
    assert ("part_status", "main_pass") in stages
    assert ("stage", "resolving") in stages
    assert ("part_status", "assembling") in stages
    assert ("part_ready", "published") in stages
    assert stages.index(("part_status", "main_pass")) < stages.index(("stage", "resolving"))
    assert stages.index(("stage", "resolving")) < stages.index(("part_status", "assembling"))
    assert stages.index(("part_status", "assembling")) < stages.index(("part_ready", "published"))

    # The events of the ready widgets are throttled per part: the three
    # widgets of one part do not fill the stream with three events.
    ready_events = [payload for payload in payloads if str(payload.get("message", "")).startswith("Виджет «")]
    assert len(ready_events) == 1

    await progress_redis.delete(stream_key(document_id))


async def test_dropped_quiz_leaves_the_page_and_keeps_the_key_of_the_other(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    user_id, document_id, part_id = await _chain(
        session_factory,
        email=f"many-directives-{uuid4()}@grasp.test",
    )
    widget_ids = {"w1": await _widget(session_factory), "w2": await _widget(session_factory)}
    widget_ids["w3"] = await _widget(session_factory)
    ledger = container.quota_ledger
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=FakeProgressNotifier(),
        dispatcher=dispatcher,
        widget_ids=widget_ids,
        quiz_outcomes={
            "q2": QuizOutcome.ready(directive_ref="q2", public=QUIZ_PUBLIC, answer=QUIZ_ANSWER),
        },
        quiz_errors=("q1",),
    )

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)

    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert part.content is not None

        quizzes = part.content["quizzes"]
        assert isinstance(quizzes, list)
        assert [quiz["ref"] for quiz in quizzes] == ["q2"]
        # The key of the remaining quiz keeps the index it had among the
        # quizzes of the part, so a repeated build gives the same key.
        assert quizzes[0]["key"] == _key(part_id, 1)
        assert part.content["answer_keys"] == {_key(part_id, 1): QUIZ_ANSWER}

        markdown = part.content["markdown"]
        assert isinstance(markdown, str)
        # The dropped quiz leaves the page, the ready one keeps its slot.
        assert '::quiz{ref="q1"}' not in markdown
        assert '::quiz{ref="q2"}' in markdown
        assert '::widget{ref="w1"}' in markdown
