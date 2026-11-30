"""The registered part task recovers real pipeline failures against PostgreSQL."""

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.bootstrap.container import ApplicationContainer
from src.app.contracts.documents.statuses import DocumentStatus, PartStatus
from src.app.contracts.progress import ProgressEventType
from src.app.contracts.quota import LedgerOp
from src.app.core.settings.solver import get_solver_settings
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.user import User
from src.app.repositories.document_part_repository import DocumentPartRepository
from src.app.repositories.document_repository import DocumentRepository
from src.app.tasks import runner
from src.app.tasks.names import PROCESS_PART_TASK
from src.worker import celery_app
from tests.support.fakes.notifications.service import FakeDocumentNotifications
from tests.support.fakes.services.progress_notifier import FakeProgressNotifier
from tests.support.fakes.services.task_dispatcher import FakeTaskDispatcher
from tests.support.fixtures.pipeline import FakeMainPass, FakeQuizGenerator, FakeWidgetResolver, build_main_pass_result

pytestmark = pytest.mark.integration


@pytest.fixture
def real_pipeline(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("SOLVER_PIPELINE", "real")
    get_solver_settings.cache_clear()
    yield
    get_solver_settings.cache_clear()


@pytest.mark.usefixtures("real_pipeline")
@pytest.mark.parametrize("stage", ["main_pass", "publish"])
@pytest.mark.parametrize("succeeds_on_retry", [False, True])
async def test_real_pipeline_error_retries_once_and_then_publishes_or_refunds(
    stage: str,
    succeeds_on_retry: bool,
    monkeypatch: pytest.MonkeyPatch,
    session_factory: async_sessionmaker[AsyncSession],
    container: ApplicationContainer,
    part_ids: tuple[UUID, UUID, UUID],
) -> None:
    user_id, document_id, part_id = part_ids
    notifier = FakeProgressNotifier()
    dispatcher = FakeTaskDispatcher()
    notifications = FakeDocumentNotifications()
    main_pass = FakeMainPass(build_main_pass_result([], markdown="## Part\n\nContent."))
    ledger = container.quota_ledger
    charge = ledger.charge
    charge_mock = AsyncMock(side_effect=charge)
    failure = RuntimeError("controlled pipeline failure")
    if stage == "main_pass":
        main_pass.error = failure
    else:
        # The publisher has already written the part when the charge fails.
        # A retry must see those writes rolled back and publish it afresh.
        charge_mock.side_effect = failure
        monkeypatch.setattr(ledger, "charge", charge_mock)

    def worker_container() -> ApplicationContainer:
        instance = ApplicationContainer()
        instance.__dict__.update(
            session_factory=session_factory,
            main_pass_service=main_pass,
            widget_resolver_port=FakeWidgetResolver(),
            quiz_generator_port=FakeQuizGenerator({}),
            progress_notifier=notifier,
            notification_service=notifications,
            task_dispatcher=dispatcher,
            quota_ledger=ledger,
        )
        return instance

    monkeypatch.setattr(runner, "ApplicationContainer", worker_container)
    async with session_factory() as session, session.begin():
        await DocumentRepository(session).set_status(document_id, DocumentStatus.GENERATING)
        await session.execute(update(User).where(User.id == user_id).values(locale="en"))
        await session.execute(
            update(DocumentPart)
            .where(DocumentPart.id == part_id)
            .values(profile={"level": "intermediate", "goal": "understand", "depth": "standard"})
        )
        await ledger.reserve(session, user_id=user_id, document_id=document_id, parts=1)

    task = celery_app.tasks[PROCESS_PART_TASK]
    with pytest.raises(RuntimeError, match="controlled pipeline failure"):
        await asyncio.to_thread(task.run, str(part_id))

    async with session_factory() as session:
        part = await DocumentPartRepository(session).get(part_id)
        assert part is not None and part.status is PartStatus.QUEUED and part.attempts == 1
        assert part.content is None and part.published_at is None and part.error == "pipeline_error"
        assert not (await session.scalars(select(GenerationLedger).where(GenerationLedger.part_id == part_id))).all()

    assert dispatcher.calls == [("enqueue_part", (part_id, False))]
    assert notifier.events[-1][1:4] == (ProgressEventType.PART_STATUS, part_id, "queued")
    assert notifications.completed == []

    if succeeds_on_retry:
        main_pass.error = None
        charge_mock.side_effect = charge
        await asyncio.to_thread(task.run, str(part_id))
    else:
        with pytest.raises(RuntimeError, match="controlled pipeline failure"):
            await asyncio.to_thread(task.run, str(part_id))

    # A duplicate delivery after the final transition is a no-op.
    await asyncio.to_thread(task.run, str(part_id))
    async with session_factory() as session:
        part = await DocumentPartRepository(session).get(part_id)
        document = await DocumentRepository(session).get(document_id)
        ops = (await session.scalars(select(GenerationLedger.op).where(GenerationLedger.part_id == part_id))).all()
        assert part is not None and part.attempts == 2
        assert document is not None
        if succeeds_on_retry:
            assert part.status is PartStatus.PUBLISHED and part.content is not None and part.error is None
            assert document.status is DocumentStatus.DONE
            assert ops == [LedgerOp.CHARGE.value]
        else:
            assert part.status is PartStatus.FAILED and part.content is None and part.error == "pipeline_error"
            assert document.status is DocumentStatus.FAILED
            assert ops == [LedgerOp.REFUND.value]

    errors = [event[2:5] for event in notifier.events if event[1] is ProgressEventType.ERROR]
    assert errors == ([] if succeeds_on_retry else [(part_id, "failed", "Part 1 failed, generation returned")])
    assert sum(event[1] is ProgressEventType.DOCUMENT_DONE for event in notifier.events) == 1
    assert notifications.completed == [document_id]
    assert dispatcher.calls == [("enqueue_part", (part_id, False))]
