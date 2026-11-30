"""Keep new generation streams separate from legacy document progress.

Revision ID: 0011_scoped_generation_progress
Revises: 0010_generation_progress_outbox
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_scoped_generation_progress"
down_revision = "0010_generation_progress_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("scoped_progress_from_index", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "scoped_progress_from_index")
