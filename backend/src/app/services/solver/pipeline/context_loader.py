"""PartContext loader implementation (story 2.7.1).

Loads the immutable context needed by the solver pipeline. Repositories are
created per session, so nothing stays open between the reads.
"""

from collections.abc import Callable, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.app.contracts.documents.document_record import DocumentRecord
from src.app.contracts.documents.image_record import ImageRecord
from src.app.contracts.documents.part_record import PartRecord
from src.app.contracts.documents.topic_node import TopicNode
from src.app.contracts.pipeline.part_context import PartContext
from src.app.contracts.solver.main_pass import PartImage, ReaderProfile
from src.app.interfaces.repositories.documents import (
    DocumentPartRepositoryProtocol,
    DocumentRepositoryProtocol,
    ImageRepositoryProtocol,
)
from src.app.interfaces.repositories.users import UserRepositoryProtocol


class PartContextLoader:
    """Loads PartContext using session-scoped repository factories."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        parts_factory: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
        documents_factory: Callable[[AsyncSession], DocumentRepositoryProtocol],
        images_factory: Callable[[AsyncSession], ImageRepositoryProtocol],
        users_factory: Callable[[AsyncSession], UserRepositoryProtocol],
    ) -> None:
        self._session_factory = session_factory
        self._parts_factory = parts_factory
        self._documents_factory = documents_factory
        self._images_factory = images_factory
        self._users_factory = users_factory

    async def load(self, part_id: UUID) -> PartContext:
        async with self._session_factory() as session:
            parts = self._parts_factory(session)
            part = await parts.get(part_id)
            if part is None:
                raise RuntimeError(f"Part {part_id} not found")

            documents = self._documents_factory(session)
            document = await documents.get(part.document_id)
            if document is None:
                raise RuntimeError(f"Document {part.document_id} not found")

            images_repo = self._images_factory(session)
            images = await images_repo.list_by_document(part.document_id)

            users = self._users_factory(session)
            locale = await users.get_locale_by_document(part.document_id)

            return self._build_context(part, document, locale, images)

    def _build_context(
        self,
        part: PartRecord,
        document: DocumentRecord,
        locale: str,
        images: Sequence[ImageRecord],
    ) -> PartContext:
        outline = document.topic_tree or ()
        topics = self._part_topics(outline, part.topic_ids)
        part_images = self._part_images(images, part.topic_ids)
        start_index = document.generation_start_index
        return PartContext(
            document_id=document.id,
            part_id=part.id,
            part_index=part.index,
            part_number=part.index - start_index + 1,
            title=part.title,
            locale=locale,
            source_markdown=part.source_markdown,
            source_ranges=part.source_ranges,
            progress_generation_index=document.progress_generation_index,
            reader_profile=self._reader_profile(part),
            document_title=document.title,
            outline=outline,
            topics=topics,
            images=part_images,
        )

    @staticmethod
    def _reader_profile(part: PartRecord) -> ReaderProfile:
        try:
            return ReaderProfile.from_mapping(part.profile)
        except ValueError as exc:
            raise RuntimeError(f"Part {part.id} has an invalid reader profile") from exc

    @staticmethod
    def _part_topics(outline: tuple[TopicNode, ...], topic_ids: Sequence[str]) -> tuple[TopicNode, ...]:
        """Keep only the topics of the part; the outline itself stays whole."""
        wanted = set(topic_ids)
        if not wanted:
            return ()
        found: list[TopicNode] = []

        def collect(node: TopicNode) -> None:
            if node.id in wanted:
                found.append(node)
            for child in node.children:
                collect(child)

        for root in outline:
            collect(root)
        return tuple(found)

    @staticmethod
    def _part_images(images: Sequence[ImageRecord], topic_ids: Sequence[str]) -> tuple[PartImage, ...]:
        """Alias the images of the part's topics as ``img_1``, ``img_2``, ...

        Images extracted from a document that carries no topic at all belong to
        every part, so the whole document set is used in that case.
        """
        wanted = set(topic_ids)
        selected = [image for image in images if image.topic_id is not None and image.topic_id in wanted]
        if not selected and not any(image.topic_id is not None for image in images):
            selected = list(images)
        return tuple(
            PartImage(
                id=image.id,
                alias=f"img_{index}",
                caption=image.caption,
                description=image.description,
            )
            for index, image in enumerate(selected, 1)
        )


def create_part_context_loader(
    session_factory: async_sessionmaker[AsyncSession],
    parts_factory: Callable[[AsyncSession], DocumentPartRepositoryProtocol],
    documents_factory: Callable[[AsyncSession], DocumentRepositoryProtocol],
    images_factory: Callable[[AsyncSession], ImageRepositoryProtocol],
    users_factory: Callable[[AsyncSession], UserRepositoryProtocol],
) -> PartContextLoader:
    """Factory to create PartContextLoader with session-scoped factories."""
    return PartContextLoader(
        session_factory=session_factory,
        parts_factory=parts_factory,
        documents_factory=documents_factory,
        images_factory=images_factory,
        users_factory=users_factory,
    )


__all__ = ["PartContextLoader", "create_part_context_loader"]
