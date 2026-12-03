"""Persist the mapping from part Markdown fragments to parsed Markdown.

Revision ID: 0009_part_source_ranges
Revises: 0008_pending_widget_recovery
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_part_source_ranges"
down_revision = "0008_pending_widget_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_parts", sa.Column("source_ranges", postgresql.JSONB(none_as_null=True), nullable=True))


def downgrade() -> None:
    op.drop_column("document_parts", "source_ranges")
