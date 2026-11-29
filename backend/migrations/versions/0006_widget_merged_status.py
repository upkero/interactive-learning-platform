"""Add 'merged' status to widgets table.

Revision ID: 0006_widget_merged_status
Revises: 0005_generation_start_index
Create Date: 2026-11-29 00:00:00.000000

"""

from alembic import op

revision = "0006_widget_merged_status"
down_revision = "0005_generation_start_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Update the CHECK constraint to include 'merged' status
    op.drop_constraint("ck_widgets_status", "widgets", type_="check")
    op.create_check_constraint(
        "ck_widgets_status",
        "widgets",
        "status IN ('active', 'excluded', 'merged')",
    )


def downgrade() -> None:
    # First, update any 'merged' widgets back to 'active' (or 'excluded')
    # since the old constraint doesn't allow 'merged'
    op.execute("UPDATE widgets SET status = 'active' WHERE status = 'merged'")
    op.drop_constraint("ck_widgets_status", "widgets", type_="check")
    op.create_check_constraint(
        "ck_widgets_status",
        "widgets",
        "status IN ('active', 'excluded')",
    )
