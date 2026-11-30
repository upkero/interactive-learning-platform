"""Track recovery activity for pending widgets on published parts.

Revision ID: 0008_pending_widget_recovery
Revises: 0007_widget_merged_status
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_pending_widget_recovery"
down_revision = "0007_widget_merged_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_parts", sa.Column("pending_widgets_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_widget_usages_pending_part_id", "widget_usages", ["part_id"], postgresql_where=sa.text("status = 'pending'")
    )


def downgrade() -> None:
    op.drop_index("ix_widget_usages_pending_part_id", table_name="widget_usages")
    op.drop_column("document_parts", "pending_widgets_checked_at")
