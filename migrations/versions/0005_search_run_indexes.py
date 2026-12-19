"""Add search history indexes for dashboard queries.

Revision ID: 0005_search_run_indexes
Revises: 0004_scheduled_availability
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_search_run_indexes"
down_revision = "0004_scheduled_availability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add indexes without changing existing search records."""
    bind = op.get_bind()
    if "search_runs" not in sa.inspect(bind).get_table_names():
        return
    existing = {index["name"] for index in sa.inspect(bind).get_indexes("search_runs")}
    indexes = (
        ("ix_search_runs_created_at", ["created_at"]),
        ("ix_search_runs_triggered_by_created_at", ["triggered_by", "created_at"]),
        ("ix_search_runs_source_created_at", ["source_id", "created_at"]),
    )
    for name, columns in indexes:
        if name not in existing:
            op.create_index(name, "search_runs", columns, unique=False)


def downgrade() -> None:
    """Keep operational indexes when rolling back application code."""
    pass
