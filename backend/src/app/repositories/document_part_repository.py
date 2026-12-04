"""Repository of document parts."""

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import exists, func, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.app.contracts.documents.part_draft import PartDraft
from src.app.contracts.documents.part_owner import PartOwner
from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.contracts.documents.part_record import PartRecord
from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.quota.ledger_entry import LedgerOp
from src.app.contracts.widgets import UsageStatus
from src.app.exceptions.documents import DocumentPartDuplicateError, DocumentsIntegrityError
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol
from src.app.models.document import Document
from src.app.models.document_part import DocumentPart
from src.app.models.generation_ledger import GenerationLedger
from src.app.models.widget_usage import WidgetUsage
from src.app.repositories._errors import constraint_name

DOCUMENT_PART_UNIQUE: str = "uq_document_parts_document_id_index"


class DocumentPartRepository(DocumentPartRepositoryProtocol):
    """CRUD-style access to the document_parts table."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _to_record(row: DocumentPart) -> PartRecord:
        return PartRecord(
            id=row.id,
            document_id=row.document_id,
            index=row.index,
            title=row.title,
            topic_ids=tuple(row.topic_ids),
            source_markdown=row.source_markdown,
            source_ranges=tuple(PartSourceRange(*span) for span in row.source_ranges or ()),
            token_count=row.token_count,
            profile=dict(row.profile),
            status=PartStatus(row.status),
            content=dict(row.content) if row.content is not None else None,
            attempts=row.attempts,
            stage_changed_at=row.stage_changed_at,
            error=row.error,
            published_at=row.published_at,
        )

    async def get(self, part_id: UUID) -> PartRecord | None:
        row = await self._session.get(DocumentPart, part_id)
        if row is None:
            return None
        # A SQL expression in an UPDATE can expire fields on a cached ORM row.
        expired = inspect(row).expired_attributes
        if expired:
            await self._session.refresh(row, attribute_names=sorted(expired))
        return self._to_record(row)

    async def lock(self, part_id: UUID) -> PartRecord | None:
        stmt = select(DocumentPart).where(DocumentPart.id == part_id).with_for_update()
        row = (await self._session.scalars(stmt)).first()
        return self._to_record(row) if row is not None else None

    async def part_owner(self, part_id: UUID) -> PartOwner | None:
        stmt = (
            select(Document.owner_id, Document.id, DocumentPart.quota_period_start)
            .join(DocumentPart)
            .where(DocumentPart.id == part_id)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return PartOwner(user_id=row[0], document_id=row[1], quota_period_start=row[2]) if row is not None else None

    async def lock_stale(
        self, *, statuses: frozenset[PartStatus], older_than: timedelta, limit: int
    ) -> list[PartRecord]:
        stmt = (
            select(DocumentPart)
            .where(
                DocumentPart.status.in_([s.value for s in statuses]),
                DocumentPart.stage_changed_at < func.now() - older_than,
            )
            .order_by(DocumentPart.stage_changed_at, DocumentPart.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return [self._to_record(row) for row in (await self._session.scalars(stmt)).all()]

    async def touch(self, part_id: UUID) -> None:
        await self._session.execute(
            update(DocumentPart).where(DocumentPart.id == part_id).values(stage_changed_at=func.now())
        )

    async def claim_stale_pending_widgets(self, *, older_than: timedelta, limit: int) -> list[UUID]:
        last_activity = func.coalesce(DocumentPart.pending_widgets_checked_at, DocumentPart.stage_changed_at)
        pending_parts = select(WidgetUsage.part_id).where(WidgetUsage.status == UsageStatus.PENDING.value)
        candidates = (
            select(DocumentPart.id)
            .where(
                DocumentPart.status == PartStatus.PUBLISHED.value,
                last_activity < func.now() - older_than,
                DocumentPart.id.in_(pending_parts),
            )
            .order_by(last_activity, DocumentPart.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .cte()
        )
        stmt = (
            update(DocumentPart)
            .where(DocumentPart.id == candidates.c.id)
            .values(pending_widgets_checked_at=func.now())
            .returning(DocumentPart.id)
        )
        return list(await self._session.scalars(stmt))

    async def mark_pending_widget_activity(self, part_id: UUID) -> bool:
        stmt = (
            update(DocumentPart)
            .where(DocumentPart.id == part_id, DocumentPart.status == PartStatus.PUBLISHED.value)
            .values(pending_widgets_checked_at=func.now())
            .returning(DocumentPart.id)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def list_by_document(self, document_id: UUID) -> list[PartRecord]:
        rows = await self._session.scalars(
            select(DocumentPart).where(DocumentPart.document_id == document_id).order_by(DocumentPart.index)
        )
        return [self._to_record(row) for row in rows.all()]

    async def count_refunded(self, part_ids: Sequence[UUID]) -> int:
        return int(
            await self._session.scalar(
                select(func.coalesce(func.sum(GenerationLedger.delta), 0)).where(
                    GenerationLedger.part_id.in_(part_ids),
                    GenerationLedger.op == LedgerOp.REFUND.value,
                )
            )
            or 0
        )

    async def has_published_since(self, document_id: UUID, start_index: int) -> bool:
        """``SELECT EXISTS`` without loading the heavy part columns."""
        stmt = select(
            exists().where(
                DocumentPart.document_id == document_id,
                DocumentPart.index >= start_index,
                DocumentPart.status == PartStatus.PUBLISHED.value,
            )
        )
        return bool(await self._session.scalar(stmt))

    async def add_many(self, document_id: UUID, parts: Sequence[PartDraft]) -> list[PartRecord]:
        """Insert new parts from the splitting plan; only flush, never commit."""
        created = [
            DocumentPart(
                document_id=document_id,
                index=draft.index,
                title=draft.title,
                topic_ids=list(draft.topic_ids),
                source_markdown=draft.source_markdown,
                source_ranges=list(draft.source_ranges) or None,
                token_count=draft.token_count,
                profile=draft.profile or {},
                content=draft.content,
                quota_period_start=draft.quota_period_start,
                status="queued",
            )
            for draft in parts
        ]
        self._session.add_all(created)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            if constraint_name(exc) == DOCUMENT_PART_UNIQUE:
                raise DocumentPartDuplicateError from exc
            raise DocumentsIntegrityError from exc
        return [self._to_record(row) for row in created]

    async def transition(
        self,
        part_id: UUID,
        expected: frozenset[PartStatus],
        to: PartStatus,
        *,
        error: str | None = None,
        bump_attempts: bool = False,
        content: dict[str, JsonValue] | None = None,
    ) -> bool:
        """Compare-and-set status change: ``UPDATE ... WHERE status IN (...) RETURNING id``.

        The transition succeeds only when the current status is in ``expected``;
        ``False`` means a concurrent caller (e.g. the watchdog) won the race.
        """
        values: dict[str, object] = {
            "status": to.value,
            "stage_changed_at": func.now(),
            "error": error,
        }
        if to is PartStatus.PUBLISHED:
            values["published_at"] = func.now()
        if bump_attempts:
            values["attempts"] = DocumentPart.attempts + 1
        if content is not None:
            values["content"] = content
        stmt = (
            update(DocumentPart)
            .where(DocumentPart.id == part_id, DocumentPart.status.in_([s.value for s in expected]))
            .values(**values)
            .returning(DocumentPart.id)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def update_content(self, part_id: UUID, content: dict[str, JsonValue]) -> bool:
        """Replace the stored content of a part; the status stays as it is."""
        stmt = update(DocumentPart).where(DocumentPart.id == part_id).values(content=content).returning(DocumentPart.id)
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None
