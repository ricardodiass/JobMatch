"""Create aggregated multi-source search batches.

Revision ID: 0002_search_batches
Revises: 0001_baseline
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_search_batches"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the durable aggregate record for one multi-source search request."""
    bind = op.get_bind()
    if "search_batches" in sa.inspect(bind).get_table_names():
        return

    op.create_table(
        "search_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("triggered_by", sa.String(length=20), nullable=False, server_default="manual"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="queued"),
        sa.Column("query_parameters", sa.JSON(), nullable=False),
        sa.Column("source_names", sa.JSON(), nullable=False),
        sa.Column("successful_source_names", sa.JSON(), nullable=False),
        sa.Column("failures", sa.JSON(), nullable=False),
        sa.Column("search_run_ids", sa.JSON(), nullable=False),
        sa.Column("records_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("postings_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("postings_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicates_detected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_search_batches_created_at",
        "search_batches",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Retain batch history when reverting an application release."""
    # Search batches are operational history; do not erase them automatically.
    pass
