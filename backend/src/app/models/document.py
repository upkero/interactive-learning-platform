"""ORM model of documents."""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.app.models.base import Base


class Document(Base):
    """A learning material uploaded by a user and kept in MinIO."""

    __tablename__ = "documents"
    # Server-generated values (created_at, updated_at onupdate) are fetched
    # via RETURNING during flush; otherwise they stay expired after an
    # UPDATE and reading them from sync code raises MissingGreenlet.
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('upload', 'gdocs')",
            name="ck_documents_source_type",
        ),
        CheckConstraint(
            "status IN ('uploaded', 'parsing', 'parsed', 'generating', 'done', 'failed')",
            name="ck_documents_status",
        ),
        CheckConstraint(
            "error_code IS NULL OR error_code IN ("
            "'parse_failed', 'gdocs_not_public', 'gdocs_import_failed', "
            "'too_many_pages', 'empty_document', 'enqueue_failed')",
            name="ck_documents_error_code",
        ),
        Index("ix_documents_owner_id", "owner_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(300))
    source_type: Mapped[str] = mapped_column(String(16))
    source_uri: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    page_count: Mapped[int | None]
    checksum: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default="uploaded")
    generation_start_index: Mapped[int] = mapped_column(Integer, server_default="0")
    scoped_progress_from_index: Mapped[int | None]
    topic_tree: Mapped[list[dict[str, Any]] | dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
