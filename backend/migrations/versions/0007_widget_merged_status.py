"""Add 'merged' status to widgets table.

Revision ID: 0007_widget_merged_status
Revises: 0006_widget_labels
Create Date: 2026-11-29 00:00:00.000000

"""

from alembic import op

revision = "0007_widget_merged_status"
down_revision = "0006_widget_labels"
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
    # Merged widgets retain their original searchable descriptions.
    op.execute("UPDATE widgets SET status = 'active', canonical_id = NULL WHERE status = 'merged'")
    op.drop_constraint("ck_widgets_status", "widgets", type_="check")
    op.create_check_constraint(
        "ck_widgets_status",
        "widgets",
        "status IN ('active', 'excluded')",
    )
