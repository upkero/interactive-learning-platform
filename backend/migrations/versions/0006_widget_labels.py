"""Persist the labels of generated widgets.

Revision ID: 0006_widget_labels
Revises: 0005_generation_start_index
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_widget_labels"
down_revision = "0005_generation_start_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("widgets", sa.Column("labels", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("widgets", "labels")
