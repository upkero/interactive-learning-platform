"""Recover failed or timed-out attempts, with quota refund in the same transaction."""

from collections.abc import Callable, Iterable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.document_record import DocumentRecord
from src.app.contracts.documents.part_record import PartRecord
from src.app.contracts.documents.recovery_outcome import RecoveryOutcome
from src.app.contracts.documents.statuses import ACTIVE_PART_STATUSES, PartStatus
from src.app.contracts.progress import ProgressEvent, ProgressEventType
from src.app.interfaces.notifications.service import DocumentNotifications
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol, DocumentRepositoryProtocol
from src.app.interfaces.repositories.generation_progress import GenerationProgressStore
from src.app.interfaces.repositories.users import UserRepositoryProtocol
from src.app.interfaces.services.generation_progress import GenerationProgressNotifier
from src.app.interfaces.services.task_dispatcher import TaskDispatcher
from src.app.services.progress.generation_progress import (
    GenerationProgressRelay,
    record_part_result,
)
from src.app.services.progress.messages import render_message
from src.app.services.progress.progress_notifier import PipelineProgressNotifier
from src.app.services.quota.quota_ledger import QuotaLedger


class PartRecovery:
    """Retry an interrupted attempt once or fail it and refund within the transaction."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        documents: Callable[[AsyncSession], DocumentRepositoryProtocol],
        ledger: QuotaLedger,
        dispatcher: TaskDispatcher,
        notifier: GenerationProgressNotifier,
        users: Callable[[AsyncSession], UserRepositoryProtocol],
        notifications: DocumentNotifications,
        max_attempts: int = 2,
        outbox: Callable[[AsyncSession], GenerationProgressStore],
    ) -> None:
        self._session_factory = session_factory
        self._parts = parts
        self._documents = documents
        self._ledger = ledger
        self._dispatcher = dispatcher
        self._notifier = notifier
        self._users = users
        self._outbox = outbox
        self._relay = GenerationProgressRelay(
            session_factory=session_factory,
            documents=documents,
            publisher=notifier,
            notifications=notifications,
            outbox=outbox,
        )
        self._max_attempts = max_attempts

    async def retry_or_fail_in(self, session: AsyncSession, part: PartRecord, *, reason: str) -> RecoveryOutcome:
        """Move a part inside the caller's transaction and return any requeue events."""
        if part.status not in ACTIVE_PART_STATUSES:
            return RecoveryOutcome()
        parts = self._parts(session)
        if part.attempts < self._max_attempts:
            transitioned = await parts.transition(part.id, ACTIVE_PART_STATUSES, PartStatus.QUEUED, error=reason)
            locale = await self._locale_in(session, part.document_id) if transitioned else "ru"
            document = await self._documents(session).get(part.document_id) if transitioned else None
            events = (
                (
                    self._part_status_event(
                        part,
                        PartStatus.QUEUED,
                        locale,
                        self._part_name(part, document),
                        document.progress_generation_index if document is not None else None,
                    ),
                )
                if transitioned
                else ()
            )
            return RecoveryOutcome(requeued=transitioned, events=events)
        return await self._fail_in(session, part, reason=reason)

    async def retry_or_fail(self, part_id: UUID, *, reason: str) -> None:
        async with self._session_factory() as session, session.begin():
            part = await self._parts(session).lock(part_id)
            outcome = (
                await self.retry_or_fail_in(session, part, reason=reason) if part is not None else RecoveryOutcome()
            )
        await self.publish(outcome.events)
        if outcome.requeued:
            await self._dispatcher.enqueue_part(part_id, high=False)
        elif part is not None:
            await self._relay.flush(part.document_id)

    async def fail(self, part_id: UUID, *, reason: str) -> None:
        async with self._session_factory() as session, session.begin():
            part = await self._parts(session).lock(part_id)
            if part is not None:
                await self._fail_in(session, part, reason=reason)
        if part is not None:
            await self._relay.flush(part.document_id)

    async def flush_pending(self, limit: int) -> None:
        await self._relay.flush_pending(limit)

    async def publish(self, events: Iterable[ProgressEvent]) -> None:
        """Publish events after the caller's transaction has committed."""
        for event in events:
            await self._notifier.emit(
                event.document_id,
                event.event_type,
                part_id=event.part_id,
                stage=event.stage,
                message=event.message,
                generation_index=event.generation_index,
            )

    async def _fail_in(self, session: AsyncSession, part: PartRecord, *, reason: str) -> RecoveryOutcome:
        """Fail, refund, and record the terminal progress in the same transaction."""
        parts = self._parts(session)
        if not await parts.transition(part.id, ACTIVE_PART_STATUSES, PartStatus.FAILED, error=reason):
            return RecoveryOutcome()
        await self._ledger.refund(session, part_id=part.id)
        documents = self._documents(session)
        document = await documents.lock(part.document_id)
        locale = await self._locale_in(session, part.document_id)
        event = PipelineProgressNotifier.part_failed(
            document_id=part.document_id,
            part_id=part.id,
            locale=locale,
            part_name=self._part_name(part, document),
        )
        await record_part_result(
            documents=documents,
            parts=parts,
            outbox=self._outbox(session),
            part_index=part.index,
            locale=locale,
            events=(event,),
        )
        return RecoveryOutcome(failed=True)

    async def _locale_in(self, session: AsyncSession, document_id: UUID) -> str:
        return await self._users(session).get_locale_by_document(document_id)

    @staticmethod
    def _part_name(part: PartRecord, document: DocumentRecord | None) -> str:
        start_index = document.generation_start_index if document is not None else 0
        return str(part.index - start_index + 1)

    @staticmethod
    def _part_status_event(
        part: PartRecord, stage: PartStatus, locale: str, part_name: str, generation_index: int | None
    ) -> ProgressEvent:
        return ProgressEvent(
            part.document_id,
            ProgressEventType.PART_STATUS,
            part_id=part.id,
            stage=stage.value,
            message=render_message(locale, ProgressEventType.PART_STATUS, stage.value, {"part": part_name}),
            generation_index=generation_index,
        )
