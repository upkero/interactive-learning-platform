"""End-to-end checks of the story 2.7 orchestration.

The pipeline runs against the real PostgreSQL schema, the progress events
go to a real Redis stream and the published page is read back over HTTP.
Acceptance: the part walks queued -> main_pass -> resolving -> assembling
-> published, the stream carries the stage events, the public answer of the
quiz never leaves the server and the quota is charged exactly once.
"""

import hashlib
import json
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue
from redis.asyncio import Redis
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.api.v1.middleware.rate_limit import limiter
from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents import DocumentStatus, MaterialRole, PartDraft, PartStatus, SourceType
from src.app.contracts.pipeline.outcomes import QuizOutcome
from src.app.contracts.progress.stream import stream_key
from src.app.contracts.quota import LedgerOp
from src.app.contracts.widgets import UsageStatus, WidgetKind
from src.app.core.clock import SystemClock
from src.app.core.fixtures import PUBLISHED_PART_FIXTURE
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
from src.app.services.progress.progress_reader import ProgressReader
from src.app.services.quota.period import current_period
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.pipeline.context_loader import PartContextLoader
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.pending_widgets import PendingWidgetFinisher
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.main import create_app
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fixtures.pipeline import (
    FakeMainPass,
    FakeQuizGenerator,
    FakeWidgetResolver,
    build_context,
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
    user_id: UUID | None = None,
    locale: str = "ru",
    fixed_part_id: UUID | None = None,
    part_title: str = "Part",
) -> tuple[UUID, UUID, UUID]:
    """Create a document with one queued part that the given user owns."""
    async with session_factory() as session, session.begin():
        owner_id = user_id
        if owner_id is None:
            owner = await UserRepository(session).create(
                email=email,
                password_hash="hash",
                monthly_limit=20,
                locale=locale,
            )
            owner_id = owner.id
        document = await DocumentRepository(session).create(
            owner_id=owner_id,
            title="Orchestration document",
            source_type=SourceType.UPLOAD,
            object_key="docs/orchestration.md",
            mime_type="text/markdown",
            size_bytes=10,
            checksum="f" * 64,
        )
        await DocumentRepository(session).set_status(document.id, DocumentStatus.GENERATING)
        await UserMaterialRepository(session).create(
            user_id=owner_id,
            document_id=document.id,
            role=MaterialRole.OWNER,
        )
        (part,) = await DocumentPartRepository(session).add_many(
            document.id,
            [
                PartDraft(
                    index=0,
                    title=part_title,
                    topic_ids=[],
                    source_markdown="# part",
                    token_count=1,
                    quota_period_start=current_period(SystemClock().today(), None).start,
                    profile=PROFILE,
                )
            ],
        )
        if fixed_part_id is not None:
            await session.execute(update(DocumentPart).where(DocumentPart.id == part.id).values(id=fixed_part_id))
    return owner_id, document.id, fixed_part_id or part.id


def _context_loader(session_factory: async_sessionmaker[AsyncSession]) -> PartContextLoader:
    return PartContextLoader(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        documents_factory=DocumentRepository,
        images_factory=ImageRepository,
        users_factory=UserRepository,
    )


def _pipeline(
    session_factory: async_sessionmaker[AsyncSession],
    ledger: QuotaLedger,
    *,
    notifier: GenerationProgressNotifier,
    dispatcher: FakeTaskDispatcher,
    widget_id: UUID | None = None,
    widget_delays: dict[str, float] | None = None,
    quiz_outcomes: dict[str, QuizOutcome] | None = None,
    quiz_errors: tuple[str, ...] = (),
    deadline_seconds: int = 255,
) -> ProcessingPipeline:
    publisher = PartPublisher(
        outbox=GenerationProgressRepository,
        documents_factory=DocumentRepository,
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        ledger=ledger,
    )
    return ProcessingPipeline(
        outbox=GenerationProgressRepository,
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        notifier=notifier,
        notifications=FakeDocumentNotifications(),
        dispatcher=dispatcher,
        main_pass=FakeMainPass(build_main_pass_result([widget_directive("w1"), quiz_directive("q1")])),
        widget_resolver=FakeWidgetResolver(
            {"w1": ready_widget(widget_directive("w1"), widget_id=widget_id)},
            delays=widget_delays,
        ),
        quiz_generator=FakeQuizGenerator(quiz_outcomes or {}, errors=quiz_errors),
        page_assembler=PageAssembler(),
        publisher=publisher,
        context_loader=_context_loader(session_factory),
        settings=PipelineSettings(widget_deadline_seconds=deadline_seconds, max_concurrency=4),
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


def _slot(content: dict[str, JsonValue], ref: str) -> dict[str, JsonValue]:
    """One widget slot of the stored content, narrowed for the assertions."""
    widgets = content["widgets"]
    assert isinstance(widgets, dict)
    slot = widgets[ref]
    assert isinstance(slot, dict)
    return slot


@pytest.mark.parametrize(
    ("locale", "messages"),
    [
        (
            "ru",
            (
                "Часть 1: упрощаю текст",
                "Часть 1: нашёл 1 виджетов, 1 заданий",
                "Виджет «Тройное рукопожатие» готов",
                "Часть 1: собираю страницу",
                "Часть 1 готова",
                "Материал готов",
            ),
        ),
        (
            "en",
            (
                "Part 1: Simplifying text",
                "Part 1: Found 1 widgets, 1 quizzes",
                "Widget «Тройное рукопожатие» is ready",
                "Part 1: Assembling page",
                "Part 1 is ready",
                "Your material is ready",
            ),
        ),
    ],
)
async def test_orchestration_streams_the_stages_and_publishes_the_part(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    progress_redis: Redis,
    locale: str,
    messages: tuple[str, ...],
) -> None:
    user_id, document_id, part_id = await _chain(
        session_factory,
        email="orchestration@grasp.test",
        locale="ru",
    )
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    notifier = RedisProgressNotifier(progress_redis, ProgressSettings())
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=notifier,
        dispatcher=dispatcher,
        widget_id=widget_id,
        quiz_outcomes={"q1": QuizOutcome.ready(directive_ref="q1", public=QUIZ_PUBLIC, answer=QUIZ_ANSWER)},
    )
    await progress_redis.delete(stream_key(document_id))

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)
        document = await DocumentRepository(session).get(document_id)
        assert document is not None and document.status is DocumentStatus.GENERATING

    await pipeline.process(part_id)

    async with session_factory() as session:
        document = await DocumentRepository(session).get(document_id)
        assert document is not None and document.status is DocumentStatus.DONE
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert part.status == PartStatus.PUBLISHED.value
        assert part.content is not None
        expected_key = hashlib.sha1(f"{part_id}0".encode()).hexdigest()[:12]
        quizzes = part.content["quizzes"]
        assert isinstance(quizzes, list)
        assert quizzes[0]["key"] == expected_key
        assert part.content["answer_keys"] == {expected_key: QUIZ_ANSWER}
        assert _slot(part.content, "w1")["status"] == "ready"

        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert [row.status for row in usages] == [UsageStatus.READY.value]

        entries = (
            await session.scalars(
                select(GenerationLedger).where(GenerationLedger.part_id == part_id).order_by(GenerationLedger.id)
            )
        ).all()
        assert [entry.op for entry in entries] == [LedgerOp.CHARGE.value]

    payloads = [
        json.loads(entry.data)
        async for entry in ProgressReader(progress_redis).follow(
            document_id, "0-0", finished_status=DocumentStatus.DONE, run_outcome="ready", locale=locale
        )
    ]
    assert [(payload["type"], payload.get("stage")) for payload in payloads] == [
        ("part_status", "main_pass"),
        ("stage", "resolving"),
        ("stage", "resolving"),  # The ready widget also emits a resolving event.
        ("part_status", "assembling"),
        ("part_ready", "published"),
        ("document_done", "done"),
    ]
    assert tuple(payload["message"] for payload in payloads) == messages
    assert payloads[4]["key_terms"] == ["SYN", "ACK"]

    await progress_redis.delete(stream_key(document_id))


async def test_published_part_matches_the_seed_and_http_contract(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    client: TestClient,
) -> None:
    fixture = json.loads(PUBLISHED_PART_FIXTURE.read_text(encoding="utf-8"))
    fixed_part_id = UUID("00000000-0000-4000-8000-000000000027")
    email = "published-contract@example.com"
    registered = client.post("/api/v1/auth/register", json={"email": email, "password": "long-enough-password"})
    assert registered.status_code == 201, registered.text
    async with session_factory() as session:
        user = await UserRepository(session).get_by_email(email)
    assert user is not None
    _, document_id, part_id = await _chain(
        session_factory, email=email, user_id=user.id, fixed_part_id=fixed_part_id, part_title=fixture["title"]
    )

    source_markdown = fixture["source_markdown"]
    context = replace(
        build_context(part_id=part_id, document_id=document_id, locale="en"),
        title=fixture["title"],
        source_markdown=source_markdown,
    )
    result = replace(
        build_main_pass_result(
            (quiz_directive(intent="Which operation does a neuron apply after the weighted sum?"),),
            markdown=source_markdown + '\n::quiz{ref="q1"}\n',
            key_terms=("neuron", "activation"),
        ),
        spans=(),
    )
    quiz = QuizOutcome.ready(
        directive_ref="q1",
        public={
            "type": "single_choice",
            "prompt": "Which operation does a neuron apply after the weighted sum?",
            "options": [
                {"id": "a", "text": "Activation"},
                {"id": "b", "text": "Pooling"},
                {"id": "c", "text": "Normalization"},
            ],
        },
        answer={
            "correct_id": "a",
            "explanation": "A neuron applies an activation.",
            "why_wrong": {"b": "Pooling is a different operation.", "c": "Normalization is a different operation."},
        },
    )
    content = PageAssembler().assemble(context, result, {}, {"q1": quiz})
    expected_content = fixture["content"]
    assert content.to_payload() == expected_content

    ledger = container.quota_ledger
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user.id, document_id=document_id, parts=1)
        assert await DocumentPartRepository(session).transition(
            part_id, frozenset({PartStatus.QUEUED}), PartStatus.ASSEMBLING
        )
    publisher = PartPublisher(
        outbox=GenerationProgressRepository,
        documents_factory=DocumentRepository,
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        ledger=ledger,
    )
    assert await publisher.publish(context, content, {}, {"q1": 0})

    response = client.get(f"/api/v1/parts/{part_id}")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "id": str(part_id),
        "document_id": str(document_id),
        "title": fixture["title"],
        "index": fixture["index"],
        "status": "published",
        "content": {key: value for key, value in expected_content.items() if key != "answer_keys"},
    }


async def test_http_part_content_never_exposes_the_answers(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    client: TestClient,
) -> None:
    email = f"orchestration-http-{uuid4()}@example.com"
    password = "long-enough-password"
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert registered.status_code == 201, registered.text

    async with session_factory() as session:
        user = await UserRepository(session).get_by_email(email)
    assert user is not None

    user_id, document_id, part_id = await _chain(
        session_factory,
        email=email,
        user_id=user.id,
    )
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=FakeProgressNotifier(),
        dispatcher=dispatcher,
        widget_id=widget_id,
        quiz_outcomes={"q1": QuizOutcome.ready(directive_ref="q1", public=QUIZ_PUBLIC, answer=QUIZ_ANSWER)},
    )

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)

    response = client.get(f"/api/v1/parts/{part_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "published"
    content = body["content"]
    assert content["quizzes"][0]["key"] == hashlib.sha1(f"{part_id}0".encode()).hexdigest()[:12]
    assert "answer_keys" not in content
    assert "answer_keys" not in response.text
    assert "correct_id" not in response.text
    assert content["widgets"]["w1"]["status"] == "ready"


async def test_timed_out_widget_stays_pending_and_failed_quiz_is_dropped(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    user_id, document_id, part_id = await _chain(
        session_factory,
        email="orchestration-timeout@grasp.test",
    )
    ledger = container.quota_ledger
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=FakeProgressNotifier(),
        dispatcher=dispatcher,
        widget_delays={"w1": 5.0},
        quiz_errors=("q1",),
        deadline_seconds=1,
    )

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)

    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert part.status == PartStatus.PUBLISHED.value
        assert part.content is not None
        slot = _slot(part.content, "w1")
        assert slot["status"] == "pending"
        assert part.content["quizzes"] == []
        assert part.content["answer_keys"] == {}

        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert [row.status for row in usages] == [UsageStatus.PENDING.value]
        assert usages[0].params is not None
        assert usages[0].params["directive"]["ref"] == "w1"

    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]


async def test_finish_pending_after_publish_replaces_the_slot_and_keeps_one_charge(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    progress_redis: Redis,
) -> None:
    user_id, document_id, part_id = await _chain(
        session_factory,
        email="orchestration-finish@grasp.test",
    )
    widget_id = await _widget(session_factory)
    ledger = container.quota_ledger
    notifier = RedisProgressNotifier(progress_redis, ProgressSettings())
    dispatcher = FakeTaskDispatcher()
    pipeline = _pipeline(
        session_factory,
        ledger,
        notifier=notifier,
        dispatcher=dispatcher,
        widget_delays={"w1": 5.0},
        deadline_seconds=1,
    )
    await progress_redis.delete(stream_key(document_id))

    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    await pipeline.process(part_id)
    assert dispatcher.calls == [("enqueue_finish_pending", (part_id,))]

    finisher = PendingWidgetFinisher(
        session_factory=session_factory,
        parts_factory=DocumentPartRepository,
        usages_factory=WidgetUsageRepository,
        context_loader=_context_loader(session_factory),
        widget_resolver=FakeWidgetResolver(
            {"w1": ready_widget(widget_directive("w1"), widget_id=widget_id)},
        ),
        notifier=notifier,
        settings=PipelineSettings(widget_deadline_seconds=255, max_concurrency=4, pending_retry_limit=2),
    )

    result = await finisher.finish(part_id)

    assert result.ready == 1
    assert result.pending == 0
    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None and part.content is not None
        assert _slot(part.content, "w1")["status"] == "ready"

        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert [row.status for row in usages] == [UsageStatus.READY.value]
        assert usages[0].widget_id == widget_id

        count = await session.scalar(
            select(func.count()).select_from(GenerationLedger).where(GenerationLedger.part_id == part_id)
        )
        assert count == 1

    payloads = await _events(progress_redis, document_id)
    assert ("stage", "resolving") in [(payload["type"], payload.get("stage")) for payload in payloads]

    await progress_redis.delete(stream_key(document_id))
