"""Read-side queries for documents (stories 1.4.3 and 1.4.5).

``GET /documents/{id}`` resolves access through ``user_materials``:
no material row — 404 ``document_not_found``, so a foreign document is
indistinguishable from a missing one. ``shared_with`` is only populated
for the owner; the source link is a presigned URL for uploads and the
original gdocs link for imports.

``GET /documents/{id}/topics`` (1.4.5) returns the parse result tree as
stored by the parser (story 1.9): ``level`` and ``tokens`` are copied
from ``TopicNode.level``/``total_tokens`` and never recalculated here.
"""

from collections.abc import Callable, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents import (
    DocumentDetails,
    DocumentRecord,
    DocumentStatus,
    MaterialRole,
    ReadableDocument,
    SourceType,
    TopicNode,
)
from src.app.contracts.documents.document_details import LatestGeneration
from src.app.contracts.documents.part_record import PartRecord
from src.app.contracts.documents.readable_document import RunOutcome
from src.app.contracts.documents.statuses import PartStatus
from src.app.exceptions.documents import DocumentNotFoundError, DocumentNotReadyError
from src.app.interfaces.repositories.documents import (
    DocumentPartRepositoryProtocol,
    DocumentRepositoryProtocol,
    UserMaterialRepositoryProtocol,
)
from src.app.interfaces.repositories.users import UserRepositoryProtocol
from src.app.interfaces.storage.object_storage_client import ObjectStorageClient

# statuses from which the topic tree is readable; the parse result of
# ``uploaded``/``parsing`` documents does not exist yet
READABLE_STATUSES = frozenset({DocumentStatus.PARSED, DocumentStatus.DONE})


class DocumentQueryService:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        documents: Callable[[AsyncSession], DocumentRepositoryProtocol],
        materials: Callable[[AsyncSession], UserMaterialRepositoryProtocol],
        parts: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        storage: ObjectStorageClient,
        users: Callable[[AsyncSession], UserRepositoryProtocol],
    ) -> None:
        self._session_factory = session_factory
        self._documents = documents
        self._materials = materials
        self._parts = parts
        self._storage = storage
        self._users = users

    async def get_readable(self, *, user_id: UUID, document_id: UUID) -> ReadableDocument:
        """Cheap authorization, owner locale and current run outcome for the SSE stream.

        The outcome is computed from the parts of the latest run
        (``index >= generation_start_index``), so the synthetic
        ``document_done`` sent after a lost Redis Stream matches the
        ``document_done`` that a worker would have published.
        """
        async with self._session_factory() as session:
            if await self._materials(session).get_role(user_id, document_id) is None:
                raise DocumentNotFoundError()
            document = await self._documents(session).get(document_id)
            if document is None:
                raise DocumentNotFoundError()
            # Narrow existence check: the SSE handshake must not load every
            # part's source_markdown and generated content just to learn one bit.
            published = await self._parts(session).has_published_since(document_id, document.generation_start_index)
            run_outcome: RunOutcome = "ready" if published else "failed"
            return ReadableDocument(
                document,
                await self._users(session).get_locale_by_document(document.id),
                run_outcome,
            )

    async def get_document(self, *, user_id: UUID, document_id: UUID) -> DocumentDetails:
        async with self._session_factory() as session:
            # A concurrent launch must not mix its parts with the previous run's boundary.
            await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            materials = self._materials(session)
            role = await materials.get_role(user_id, document_id)
            if role is None:
                raise DocumentNotFoundError()
            document = await self._documents(session).get(document_id)
            if document is None:  # a dangling material row must not crash the read
                raise DocumentNotFoundError()
            part_repository = self._parts(session)
            parts = await part_repository.list_by_document(document_id)
            latest_generation = await _latest_generation(document, parts, part_repository)
            shared_with = tuple(await materials.list_shared_with(document_id)) if role is MaterialRole.OWNER else ()
        return DocumentDetails(
            document=document,
            role=role,
            source_url=self._source_url(document),
            parts=tuple(parts),
            shared_with=shared_with,
            latest_generation=latest_generation,
        )

    def _source_url(self, document: DocumentRecord) -> str | None:
        if document.source_type is SourceType.GDOCS:
            return document.source_uri
        return self._storage.presign_get_url(bucket="documents", key=document.object_key)

    async def get_topic_tree(self, *, user_id: UUID, document_id: UUID) -> tuple[TopicNode, ...]:
        """The parsed topic tree of an accessible document (story 1.4.5)."""
        async with self._session_factory() as session:
            role = await self._materials(session).get_role(user_id, document_id)
            if role is None:
                raise DocumentNotFoundError()
            document = await self._documents(session).get(document_id)
            if document is None:  # a dangling material row must not crash the read
                raise DocumentNotFoundError()
        self._assert_parsed(document)
        return document.topic_tree or ()

    @staticmethod
    def _assert_parsed(document: DocumentRecord) -> None:
        """Refuse the tree of a document that has none (409).

        ``failed`` documents carry the parse error code in ``extra`` under
        the unified error format: the client translates the code, never
        the human text.
        """
        if document.status is DocumentStatus.FAILED:
            if document.error_code is None and document.topic_tree:
                return
            reason = document.error_code.value if document.error_code is not None else None
            raise DocumentNotReadyError(
                detail="Document processing failed.", extra={"status": "failed", "reason": reason}
            )
        if document.status not in READABLE_STATUSES:
            raise DocumentNotReadyError(extra={"status": document.status.value})


async def _latest_generation(
    document: DocumentRecord,
    parts: Sequence[PartRecord],
    repository: DocumentPartRepositoryProtocol,
) -> LatestGeneration | None:
    start = document.generation_start_index
    # Current launches record an explicit boundary, including the first at index zero.
    # Older rows with only the default zero may contain parts from several launches.
    if document.progress_generation_index is None and start == 0:
        return None

    current = [part for part in parts if part.index >= start]
    if not current:
        return None

    failed = [part.id for part in current if part.status is PartStatus.FAILED]
    published = sum(part.status is PartStatus.PUBLISHED for part in current)
    refunded = await repository.count_refunded(failed) if failed else 0
    if published + len(failed) < len(current):
        return LatestGeneration(start, "generating", refunded)
    if not published:
        return LatestGeneration(start, "failed", refunded)
    return LatestGeneration(start, "partial" if failed else "succeeded", refunded)


__all__ = ["READABLE_STATUSES", "DocumentQueryService"]
