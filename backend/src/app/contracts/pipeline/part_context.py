"""Context shared by every stage of one part-processing run."""

from dataclasses import dataclass
from uuid import UUID

from src.app.contracts.documents.part_plan import PartSourceRange
from src.app.contracts.documents.topic_node import TopicNode
from src.app.contracts.solver.main_pass import MainPassInput, PartImage, ReaderProfile


@dataclass(frozen=True, slots=True)
class PartContext:
    """Immutable input of the solver pipeline for one document part."""

    document_id: UUID
    part_id: UUID
    part_index: int
    part_number: int
    title: str
    locale: str
    source_markdown: str
    reader_profile: ReaderProfile
    document_title: str
    outline: tuple[TopicNode, ...]
    topics: tuple[TopicNode, ...]
    images: tuple[PartImage, ...]
    source_ranges: tuple[PartSourceRange, ...] = ()
    progress_generation_index: int | None = None

    @property
    def topic_titles(self) -> tuple[str, ...]:
        return tuple(topic.title for topic in self.topics)

    def to_main_pass_input(self) -> MainPassInput:
        """Build the payload accepted by the already implemented main pass."""
        return MainPassInput(
            document_id=self.document_id,
            part_id=self.part_id,
            document_title=self.document_title,
            outline=self.outline,
            part_title=self.title,
            part_markdown=self.source_markdown,
            part_topics=self.topic_titles,
            profile=self.reader_profile,
            images=self.images,
            source_ranges=self.source_ranges,
        )


__all__ = ["PartContext"]
