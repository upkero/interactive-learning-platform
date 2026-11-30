"""Persist generation events in the same transaction as status changes.

Revision ID: 0010_generation_progress_outbox
Revises: 0009_part_source_ranges
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_generation_progress_outbox"
down_revision = "0009_part_source_ranges"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generation_progress_outbox",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("generation_start_index", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_generation_progress_outbox_document_id_id", "generation_progress_outbox", ["document_id", "id"])


def downgrade() -> None:
    op.drop_table("generation_progress_outbox")
