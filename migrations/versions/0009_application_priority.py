"""Add priority to private job applications.

Revision ID: 0009_application_priority
Revises: 0008_job_match_snapshots
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_application_priority"
down_revision = "0008_job_match_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add a safe default priority to existing application records."""
    bind = op.get_bind()
    if "job_applications" not in sa.inspect(bind).get_table_names():
        return
    existing = {
        column["name"] for column in sa.inspect(bind).get_columns("job_applications")
    }
    if "priority" not in existing:
        op.add_column(
            "job_applications",
            sa.Column("priority", sa.String(20), nullable=False, server_default="normal"),
        )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("job_applications")}
    if "ix_job_applications_priority" not in indexes:
        op.create_index(
            "ix_job_applications_priority",
            "job_applications",
            ["priority"],
            unique=False,
        )


def downgrade() -> None:
    """Keep user priorities when rolling back application code."""
    pass
