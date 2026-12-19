"""Persist opaque Jobicy pagination cursors on search runs.

Revision ID: 0007_search_run_cursors
Revises: 0006_search_run_membership
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_search_run_cursors"
down_revision = "0006_search_run_membership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add cursor fields without rewriting existing search history."""
    bind = op.get_bind()
    if "search_runs" not in sa.inspect(bind).get_table_names():
        return
    existing = {column["name"] for column in sa.inspect(bind).get_columns("search_runs")}
    for name in ("cursor_in", "cursor_out"):
        if name not in existing:
            op.add_column("search_runs", sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    """Retain pagination progress when rolling back application code."""
    pass
