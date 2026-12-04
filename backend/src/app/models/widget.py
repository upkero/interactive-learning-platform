"""ORM model of widgets (both config- and code-generated kinds)."""

import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.app.models.base import Base


class Widget(Base):
    """An interactive widget attached to a document part.

    Two kinds share this table:
    - config: rendered as a React primitive configuration;
    - code: a declarative program or a legacy compiled React module.
    The CHECK constraint keeps the kind-specific fields consistent.
    """

    __tablename__ = "widgets"
    __table_args__ = (
        CheckConstraint("kind IN ('config', 'code')", name="ck_widgets_kind"),
        CheckConstraint("status IN ('active', 'excluded', 'merged')", name="ck_widgets_status"),
        CheckConstraint(
            """
            (kind = 'config' AND primitive_id IS NOT NULL AND mode IS NOT NULL AND params IS NOT NULL
                AND format IS NULL AND format_version IS NULL AND widget_program IS NULL)
            OR (kind = 'code' AND (
                (source_tsx IS NOT NULL AND compiled_js IS NOT NULL AND widget_program IS NULL AND (
                    (format IS NULL AND format_version IS NULL)
                    OR (format IS NOT DISTINCT FROM 'react-esm' AND format_version IS NOT DISTINCT FROM 1)))
                OR (format IS NOT DISTINCT FROM 'grasp-json' AND format_version IS NOT DISTINCT FROM 2
                    AND source_tsx IS NULL AND compiled_js IS NULL
                    AND jsonb_typeof(widget_program) IS NOT DISTINCT FROM 'object'
                    AND (widget_program -> 'version') IS NOT DISTINCT FROM '2'::jsonb)
            ))
            """,
            name="ck_widgets_kind_fields",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16))
    primitive_id: Mapped[str | None] = mapped_column(ForeignKey("primitives.id", ondelete="SET NULL"))
    mode: Mapped[str | None] = mapped_column(String(32))
    params: Mapped[dict[str, Any] | None]
    labels: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    source_tsx: Mapped[str | None] = mapped_column(Text)
    compiled_js: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str | None] = mapped_column(String(16))
    format_version: Mapped[int | None]
    widget_program: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    canonical_id: Mapped[UUID | None] = mapped_column(ForeignKey("widgets.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(server_default="1")
    created_from_part_id: Mapped[UUID | None] = mapped_column(ForeignKey("document_parts.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
