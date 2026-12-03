"""Part publisher with atomic transaction (story 2.7.1)."""

import logging
from collections.abc import Callable, Mapping
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.statuses import PartStatus
from src.app.contracts.pipeline.outcomes import WidgetOutcome
from src.app.contracts.pipeline.page_content import PageContent
from src.app.contracts.pipeline.part_context import PartContext
from src.app.interfaces.repositories.documents import DocumentPartRepositoryProtocol, DocumentRepositoryProtocol
from src.app.interfaces.repositories.generation_progress import GenerationProgressStore
from src.app.interfaces.repositories.widgets import WidgetUsageRepositoryProtocol
from src.app.interfaces.services.pipeline_stages import PartPublisherPort
from src.app.services.progress.generation_progress import record_part_result
from src.app.services.progress.progress_notifier import PipelineProgressNotifier
from src.app.services.quota.quota_ledger import QuotaLedger
from src.app.services.solver.pipeline.widget_usages import write_usage

logger = logging.getLogger(__name__)


class PartPublisher(PartPublisherPort):
    """Commit content, widget usage, status, quota charge, and progress together."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts_factory: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        usages_factory: Callable[[AsyncSession], WidgetUsageRepositoryProtocol],
        ledger: QuotaLedger,
        documents_factory: Callable[[AsyncSession], DocumentRepositoryProtocol],
        outbox: Callable[[AsyncSession], GenerationProgressStore],
    ) -> None:
        self._session_factory = session_factory
        self._parts_factory = parts_factory
        self._usages_factory = usages_factory
        self._ledger = ledger
        self._documents = documents_factory
        self._outbox = outbox

    async def publish(
        self,
        context: PartContext,
        content: PageContent,
        widgets: Mapping[str, WidgetOutcome],
        directive_positions: Mapping[str, int],
    ) -> bool:
        """
        Atomically publish the part.

        Order (in single transaction):
        1. Transition part to PUBLISHED with content (sets published_at)
        2. Upsert widget_usages with directive positions
        3. Charge quota
        4. Queue progress and finalize the generation when its parts are terminal

        - If already published -> full no-op (no double charge)
        - Widget usage position = directive position in Markdown
        - Pending usage stores serialized directive + fallback for 2.7.4
        """
        part_id = context.part_id

        async with self._session_factory() as session, session.begin():
            parts_repo = self._parts_factory(session)
            part = await parts_repo.lock(part_id)
            if part is None:
                return False

            # Idempotent: already published -> full no-op
            if part.status is PartStatus.PUBLISHED:
                logger.info("part.already_published", extra={"part_id": str(part_id)})
                return False

            # 1. Transition part to PUBLISHED with content (sets published_at)
            transitioned = await parts_repo.transition(
                part_id,
                frozenset({PartStatus.ASSEMBLING}),
                PartStatus.PUBLISHED,
                content=content.to_payload(),
            )
            if not transitioned:
                logger.warning("part.publish_transition_failed", extra={"part_id": str(part_id)})
                return False

            # 2. Upsert widget_usages with directive positions
            usages_repo = self._usages_factory(session)
            await self._upsert_widget_usages(usages_repo, part_id, widgets, directive_positions)

            # 3. Charge quota in the same transaction
            await self._ledger.charge(session, part_id=part_id)

            event = PipelineProgressNotifier.part_ready_event(
                document_id=context.document_id,
                part_id=part_id,
                locale=context.locale,
                part_name=str(context.part_number),
                key_terms=content.key_terms,
            )
            await record_part_result(
                documents=self._documents(session),
                parts=parts_repo,
                outbox=self._outbox(session),
                part_index=part.index,
                locale=context.locale,
                events=(event,),
            )

        return True

    async def _upsert_widget_usages(
        self,
        usages_repo: WidgetUsageRepositoryProtocol,
        part_id: UUID,
        widgets: Mapping[str, WidgetOutcome],
        directive_positions: Mapping[str, int],
    ) -> None:
        """Upsert widget usages by (part_id, directive_ref) with directive positions."""
        for ref, outcome in widgets.items():
            position = directive_positions.get(ref, 0)
            await self._upsert_widget_usage(usages_repo, part_id, ref, outcome, position)

    async def _upsert_widget_usage(
        self,
        usages_repo: WidgetUsageRepositoryProtocol,
        part_id: UUID,
        directive_ref: str,
        outcome: WidgetOutcome,
        position: int,
    ) -> None:
        """Upsert single widget usage."""
        await write_usage(usages_repo, part_id, directive_ref, outcome, position)


__all__ = ["PartPublisher"]
