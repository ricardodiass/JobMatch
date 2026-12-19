"""Track exact search membership and conservative absence signals.

Revision ID: 0006_search_run_membership
Revises: 0005_search_run_indexes
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_search_run_membership"
down_revision = "0005_search_run_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add exact result membership without rewriting historical runs."""
    bind = op.get_bind()
    if "search_runs" not in sa.inspect(bind).get_table_names():
        return
    existing = {
        column["name"] for column in sa.inspect(bind).get_columns("search_runs")
    }
    additions = (
        sa.Column("posting_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("not_seen_posting_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("collection_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    for column in additions:
        if column.name not in existing:
            op.add_column("search_runs", column)


def downgrade() -> None:
    """Retain search membership and absence history on downgrade."""
    pass
