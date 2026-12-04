"""Store declarative widget programs alongside existing React modules.

Revision ID: 0012_widget_program_formats
Revises: 0011_scoped_generation_progress
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012_widget_program_formats"
down_revision = "0011_scoped_generation_progress"
branch_labels = None
depends_on = None

_WIDGET_LEGACY_FIELDS = (
    "(kind = 'config' AND primitive_id IS NOT NULL AND mode IS NOT NULL AND params IS NOT NULL) OR "
    "(kind = 'code' AND source_tsx IS NOT NULL AND compiled_js IS NOT NULL)"
)
_WIDGET_FORMAT_FIELDS = """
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
"""


def upgrade() -> None:
    op.add_column("widgets", sa.Column("format", sa.String(16), nullable=True))
    op.add_column("widgets", sa.Column("format_version", sa.Integer(), nullable=True))
    op.add_column("widgets", sa.Column("widget_program", postgresql.JSONB(), nullable=True))
    op.execute("UPDATE widgets SET format = 'react-esm', format_version = 1 WHERE kind = 'code'")
    op.drop_constraint("ck_widgets_kind_fields", "widgets", type_="check")
    op.create_check_constraint("ck_widgets_kind_fields", "widgets", _WIDGET_FORMAT_FIELDS)


def downgrade() -> None:
    op.execute("LOCK TABLE widgets IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM widgets WHERE format = 'grasp-json') THEN
                RAISE EXCEPTION 'Cannot downgrade 0012 while JSON v2 widgets exist. Keep the 0012 schema for rollback.';
            END IF;
        END
        $$;
    """)
    op.drop_constraint("ck_widgets_kind_fields", "widgets", type_="check")
    op.create_check_constraint("ck_widgets_kind_fields", "widgets", _WIDGET_LEGACY_FIELDS)
    op.drop_column("widgets", "widget_program")
    op.drop_column("widgets", "format_version")
    op.drop_column("widgets", "format")
