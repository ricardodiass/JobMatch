"""Persist meaningful compatibility recalculation history.

Revision ID: 0008_job_match_snapshots
Revises: 0007_search_run_cursors
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_job_match_snapshots"
down_revision = "0007_search_run_cursors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create immutable score snapshots without rewriting current match results."""
    bind = op.get_bind()
    if "job_match_snapshots" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "job_match_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_posting_id",
            sa.Integer(),
            sa.ForeignKey("job_postings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("score", sa.Numeric(5, 2), nullable=False),
        sa.Column("criterion_scores", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("requirements_met", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("requirements_missing", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("activity_keywords_matched", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("activity_keywords_missing", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("matching_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("profile_fingerprint", sa.String(64), nullable=True),
        sa.Column("config_fingerprint", sa.String(64), nullable=True),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_job_match_snapshots_profile_posting_evaluated",
        "job_match_snapshots",
        ["profile_id", "job_posting_id", "evaluated_at"],
        unique=False,
    )


def downgrade() -> None:
    """Preserve compatibility history when rolling back application code."""
    pass
