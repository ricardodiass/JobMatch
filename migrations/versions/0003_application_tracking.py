"""Add private application follow-up records.

Revision ID: 0003_application_tracking
Revises: 0002_search_batches
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_application_tracking"
down_revision = "0002_search_batches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create application tracking without changing existing vacancy or match history."""
    bind = op.get_bind()
    if "job_applications" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "job_applications",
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
        sa.Column("status", sa.String(length=30), nullable=False, server_default="interested"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status_changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "profile_id",
            "job_posting_id",
            name="uq_application_profile_posting",
        ),
    )
    op.create_index(
        "ix_job_applications_status",
        "job_applications",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_job_applications_updated_at",
        "job_applications",
        ["updated_at"],
        unique=False,
    )


def downgrade() -> None:
    """Preserve application history; dropping this table requires an explicit data export."""
    pass
