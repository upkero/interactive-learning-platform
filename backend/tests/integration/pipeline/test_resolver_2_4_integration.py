"""Joint run of the pipeline of story 2.7 with the resolver of story 2.4.

The adapter between the two stories is the only place where their contracts
meet. The test proves three things:

* the resolver of story 2.4 answers through the port of story 2.7 with the
  slot of a ready widget and with the replacement of a widget it could not
  build;
* the resolver does not write the usage rows itself: the publisher writes
  them in the transaction that publishes the part, so a part is never left
  with the usage rows of a page that was not published;
* the part of the joint run walks the stages and charges the quota once.
"""

from collections.abc import Sequence
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.statuses import PartStatus, SourceType
from src.app.contracts.pipeline.outcomes import QuizOutcome
from src.app.contracts.pipeline.requests import WidgetResolveRequest
from src.app.contracts.solver.main_pass import MainPassDirective
from src.app.contracts.solver.valid_config import ValidConfig
from src.app.contracts.solver.widget_candidate import WidgetCandidate
from src.app.contracts.widgets import UsageStatus, WidgetKind
from src.app.contracts.widgets.primitive_record import PrimitiveRecord
from src.app.core.clock import SystemClock
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.repositories.generation_progress_repository import GenerationProgressRepository
from src.app.repositories.image_repository import ImageRepository
from src.app.repositories.primitive_repository import PrimitiveRepository
from src.app.repositories.user_repository import UserRepository
from src.app.repositories.widget_description_repository import WidgetDescriptionRepository
from src.app.repositories.widget_repository import WidgetRepository
from src.app.repositories.widget_usage_repository import WidgetUsageRepository
from src.app.services.quota.period import current_period
from src.app.services.solver.pipeline.context_loader import PartContextLoader
from src.app.services.solver.pipeline.page_assembler import PageAssembler
from src.app.services.solver.pipeline.part_publisher import PartPublisher
from src.app.services.solver.pipeline.processing_pipeline import ProcessingPipeline
from src.app.services.solver.pipeline.widget_resolver_adapter import (
    DeferredUsageWidgetLibrary,
    WidgetResolverAdapter,
)
from src.app.services.solver.resolver.config_assembler import ConfigAssembler
from src.app.services.solver.resolver.config_validator import ConfigValidator, ValidationResult
from src.app.services.solver.resolver.describer import Describer
from src.app.services.solver.resolver.llm_outputs import RerankVerdict, WidgetDescriptionDraft
from src.app.services.solver.resolver.reranker import Reranker
from src.app.services.solver.resolver.resolver import Resolver
from src.app.services.solver.search.widget_search import WidgetSearch
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fixtures.pipeline import (
    FakeMainPass,
    FakeQuizGenerator,
    build_main_pass_result,
    quiz_directive,
    widget_directive,
)

pytestmark = pytest.mark.integration

PROFILE = {"level": "intermediate", "goal": "understand", "depth": "standard"}
EMBEDDING = [0.01] * 1024


# ---------------------------------------------------------------------------
# Test doubles of the stages of story 2.4 that need no model
# ---------------------------------------------------------------------------


class _Search(WidgetSearch):
    """Search that offers the widget of the library as the only candidate."""

    def __init__(self, candidates: Sequence[WidgetCandidate]) -> None:
        self._candidates = list(candidates)
        self.queries: list[str] = []

    async def search(
        self,
        intent: str,
        k: int = 5,
        primitive_hint: str | None = None,
    ) -> list[WidgetCandidate]:
        self.queries.append(intent)
        return list(self._candidates)


class _Reranker(Reranker):
    """Reranker with a prepared verdict."""

    def __init__(self, verdict: RerankVerdict | None) -> None:
        self._verdict = verdict

    async def choose(
        self,
        request: MainPassDirective,
        candidates: Sequence[WidgetCandidate],
    ) -> RerankVerdict | None:
        return self._verdict


class _Assembler(ConfigAssembler):
    """Config assembler that never builds a configuration."""

    def __init__(self) -> None:
        """No model and no catalog: the assembler never runs."""

    async def build(self, directive: MainPassDirective) -> ValidConfig | None:
        return None


class _Validator(ConfigValidator):
    """Config validator that must not be called in these runs."""

    def __init__(self) -> None:
        """No model and no catalog: the validator never runs."""

    async def check(
        self,
        directive: MainPassDirective,
        config: ValidConfig,
    ) -> ValidationResult:
        raise AssertionError("the config validator must not be called")


class _Describer(Describer):
    """Describer that must not be called in these runs."""

    def __init__(self) -> None:
        """No model: the describer never runs."""

    async def describe_config(
        self,
        widget_id: UUID,
        config: ValidConfig,
        primitive_record: PrimitiveRecord,
        *,
        locale: str = "ru",
    ) -> WidgetDescriptionDraft:
        raise AssertionError("the describer must not be called")

    async def describe_code(
        self,
        widget_id: UUID,
        source_tsx: str,
        screenshot_base64: str,
        *,
        locale: str = "ru",
    ) -> WidgetDescriptionDraft:
        raise AssertionError("the describer must not be called")


class _Embeddings:
    """Embedding service that must not be called in these runs."""

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise AssertionError("the embedding service must not be called")


# ---------------------------------------------------------------------------
# Fixtures and builders
# ---------------------------------------------------------------------------


async def _chain(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[UUID, UUID, UUID]:
    """Create a user, a document and one queued part with a reader profile."""
    async with session_factory() as session, session.begin():
        user = await UserRepository(session).create(
            email="joint@grasp.test",
            password_hash="hash",
            monthly_limit=20,
        )
        document = await DocumentRepository(session).create(
            owner_id=user.id,
            title="Joint document",
            source_type=SourceType.UPLOAD,
            object_key="docs/joint.md",
            mime_type="text/markdown",
            size_bytes=10,
            checksum="d" * 64,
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
    return user.id, document.id, part.id


async def _config_widget(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[UUID, WidgetCandidate]:
    """A config widget of the library with its main description."""
    async with session_factory() as session, session.begin():
        await PrimitiveRepository(session).upsert(
            primitive_id="graph-messages",
            version="1.0.0",
            description="Сообщения TCP по шагам",
            modes=["steps"],
            params_schema={"type": "object"},
        )
        widget = await WidgetRepository(session).create(
            kind=WidgetKind.CONFIG,
            primitive_id="graph-messages",
            mode="steps",
            params={"nodes": [{"id": "client"}]},
        )
        await WidgetDescriptionRepository(session).create(
            widget_id=widget.id,
            text="Показывает сообщения TCP по шагам handshake",
            is_paraphrase=False,
            embedding=EMBEDDING,
        )
    candidate = WidgetCandidate(
        widget_id=widget.id,
        kind=widget.kind,
        primitive_id=widget.primitive_id,
        mode=widget.mode,
        params=widget.params,
        matched_text="Показывает сообщения TCP по шагам handshake",
        description="Показывает сообщения TCP по шагам handshake",
        distance=0.1,
    )
    return widget.id, candidate


def _library(session_factory: async_sessionmaker[AsyncSession]) -> DeferredUsageWidgetLibrary:
    return DeferredUsageWidgetLibrary(
        session_factory=session_factory,
        widget_repo=WidgetRepository,
        widget_desc_repo=WidgetDescriptionRepository,
        widget_usage_repo=WidgetUsageRepository,
        primitive_repo=PrimitiveRepository,
    )


def _resolver(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    candidates: Sequence[WidgetCandidate] = (),
    verdict: RerankVerdict | None = None,
) -> Resolver:
    """The real resolver of story 2.4 with the model stages replaced."""
    return Resolver(
        search=_Search(candidates),
        reranker=_Reranker(verdict),
        assembler=_Assembler(),
        validator=_Validator(),
        library=_library(session_factory),
        describer=_Describer(),
        embeddings=_Embeddings(),
    )


def _adapter(
    session_factory: async_sessionmaker[AsyncSession],
    resolver: Resolver,
) -> WidgetResolverAdapter:
    return WidgetResolverAdapter(
        resolver=resolver,
        session_factory=session_factory,
        widgets_factory=WidgetRepository,
    )


async def _usage_count(session_factory: async_sessionmaker[AsyncSession]) -> int:
    async with session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(WidgetUsage))
        return int(count or 0)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_ready_widget_is_translated_into_the_slot_of_story_2_7(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A reused widget becomes a ready slot with the kind of its record."""
    widget_id, candidate = await _config_widget(session_factory)
    resolver = _resolver(
        session_factory,
        candidates=[candidate],
        verdict=RerankVerdict(choice="c1", fits_as_is=True, reason="the data fits"),
    )
    adapter = _adapter(session_factory, resolver)

    outcome = await adapter.resolve(
        WidgetResolveRequest(
            part_id=UUID(int=1),
            directive=widget_directive("w1", intent="Тройное рукопожатие"),
            position=3,
            locale="ru",
        )
    )

    assert outcome.status == "ready"
    assert outcome.kind == "config"
    assert outcome.widget_id == widget_id
    assert outcome.primitive_id == "graph-messages"
    assert outcome.mode == "steps"
    assert outcome.params == {"nodes": [{"id": "client"}]}
    # The title of a ready slot is the description of the widget.
    assert outcome.title == "Показывает сообщения TCP по шагам handshake"


async def test_resolver_does_not_write_the_usage_rows(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The usage row appears only when the publisher writes it."""
    widget_id, candidate = await _config_widget(session_factory)
    resolver = _resolver(
        session_factory,
        candidates=[candidate],
        verdict=RerankVerdict(choice="c1", fits_as_is=True, reason="the data fits"),
    )
    adapter = _adapter(session_factory, resolver)

    outcome = await adapter.resolve(WidgetResolveRequest(part_id=UUID(int=1), directive=widget_directive("w1")))

    assert outcome.status == "ready"
    assert outcome.widget_id == widget_id
    assert await _usage_count(session_factory) == 0


async def test_fallback_of_the_resolver_becomes_the_replacement_of_the_slot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A widget the resolver could not build becomes a fallback slot."""
    resolver = _resolver(session_factory)
    adapter = _adapter(session_factory, resolver)

    outcome = await adapter.resolve(
        WidgetResolveRequest(part_id=UUID(int=1), directive=widget_directive("w1"), locale="ru")
    )

    assert outcome.status == "fallback"
    assert outcome.fallback is not None
    assert outcome.fallback.kind == "text"
    assert outcome.fallback.text


async def test_picture_fallback_of_the_resolver_keeps_the_picture(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The fallback of the resolver points at the picture of the part."""
    resolver = _resolver(session_factory)
    adapter = _adapter(session_factory, resolver)
    image_id = UUID(int=2)

    outcome = await adapter.resolve(
        WidgetResolveRequest(
            part_id=UUID(int=1),
            directive=MainPassDirective(
                ref="w1",
                kind="widget",
                intent="Схема соединения",
                source_span="",
                image_id="img_1",
            ),
            image_ids={"img_1": image_id},
            locale="ru",
        )
    )

    assert outcome.status == "fallback"
    assert outcome.fallback is not None
    assert outcome.fallback.kind == "image"
    assert outcome.fallback.image_id == str(image_id)


async def test_part_is_published_with_the_resolver_of_story_2_4(
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
) -> None:
    """The whole pipeline runs on the resolver of story 2.4."""
    user_id, document_id, part_id = await _chain(session_factory)
    widget_id, candidate = await _config_widget(session_factory)
    resolver = _resolver(
        session_factory,
        candidates=[candidate],
        verdict=RerankVerdict(choice="c1", fits_as_is=True, reason="the data fits"),
    )
    adapter = _adapter(session_factory, resolver)

    ledger = container.quota_ledger
    async with session_factory() as session, session.begin():
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    pipeline = ProcessingPipeline(
        outbox=GenerationProgressRepository,
        session_factory=session_factory,
        parts=DocumentPartRepository,
        documents=DocumentRepository,
        notifier=FakeProgressNotifier(),
        notifications=FakeDocumentNotifications(),
        dispatcher=FakeTaskDispatcher(),
        main_pass=FakeMainPass(
            build_main_pass_result(
                [widget_directive("w1"), quiz_directive("q1")],
                markdown='## Part\n\n::widget{ref="w1"}\n\n::quiz{ref="q1"}',
            )
        ),
        widget_resolver=adapter,
        quiz_generator=FakeQuizGenerator(
            {
                "q1": QuizOutcome.ready(
                    directive_ref="q1",
                    public={"type": "single_choice", "prompt": "Что такое ACK?", "options": []},
                    answer={"correct_id": "a"},
                    key="key-q1",
                )
            }
        ),
        page_assembler=PageAssembler(),
        publisher=PartPublisher(
            outbox=GenerationProgressRepository,
            documents_factory=DocumentRepository,
            session_factory=session_factory,
            parts_factory=DocumentPartRepository,
            usages_factory=WidgetUsageRepository,
            ledger=ledger,
        ),
        context_loader=PartContextLoader(
            session_factory=session_factory,
            parts_factory=DocumentPartRepository,
            documents_factory=DocumentRepository,
            images_factory=ImageRepository,
            users_factory=UserRepository,
        ),
        settings=container.pipeline_settings,
    )

    await pipeline.process(part_id)

    async with session_factory() as session:
        part = await session.get(DocumentPart, part_id)
        assert part is not None
        assert part.status == PartStatus.PUBLISHED.value
        content = part.content or {}
        slot = content["widgets"]["w1"]
        assert slot["status"] == "ready"
        assert slot["kind"] == "config"
        assert slot["widget_id"] == str(widget_id)

        usages = (await session.scalars(select(WidgetUsage).where(WidgetUsage.part_id == part_id))).all()
        assert [row.status for row in usages] == [UsageStatus.READY.value]
        assert usages[0].widget_id == widget_id

        charges = (await session.scalars(select(GenerationLedger).where(GenerationLedger.part_id == part_id))).all()
        assert len(charges) == 1
