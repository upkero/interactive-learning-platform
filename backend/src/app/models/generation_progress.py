"""Progress events awaiting delivery to a document's Redis stream."""

from uuid import UUID, uuid4

from sqlalchemy import BigInteger, ForeignKey, Identity, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.app.contracts.progress.event import ProgressPayload
from src.app.models.base import Base


class GenerationProgressEntry(Base):
    __tablename__ = "generation_progress_outbox"
    __table_args__ = (Index("ix_generation_progress_outbox_document_id_id", "document_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    generation_start_index: Mapped[int]
    event_id: Mapped[UUID] = mapped_column(default=uuid4)
    payload: Mapped[ProgressPayload] = mapped_column(JSONB)
