"""Add opt-in daily Jobicy availability monitoring.

Revision ID: 0004_scheduled_availability
Revises: 0003_application_tracking
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_scheduled_availability"
down_revision = "0003_application_tracking"
branch_labels = None
depends_on = None

_COLUMNS = (
    (
        "availability_auto_enabled",
        sa.Boolean(),
        False,
        sa.false(),
    ),
    ("last_availability_check_at", sa.DateTime(timezone=True), True, None),
    (
        "availability_last_run_status",
        sa.String(length=30),
        False,
        "never",
    ),
    (
        "availability_last_run_summary",
        sa.Text(),
        False,
        "",
    ),
)


def upgrade() -> None:
    """Add disabled-by-default settings without changing existing search preferences."""
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "automation_settings" not in tables:
        return

    existing = {
        column["name"] for column in sa.inspect(bind).get_columns("automation_settings")
    }
    for name, column_type, nullable, server_default in _COLUMNS:
        if name not in existing:
            op.add_column(
                "automation_settings",
                sa.Column(
                    name,
                    column_type,
                    nullable=nullable,
                    server_default=server_default,
                ),
            )


def downgrade() -> None:
    """Keep monitoring preferences and their history when reverting application code."""
    pass
