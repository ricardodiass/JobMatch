"""Adopt existing JobMatch databases and create missing MVP tables.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

from jobmatch import models  # noqa: F401
from jobmatch.database import Base

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

_LEGACY_SOURCE_COLUMNS = (
    ("robots_target_url", sa.String(length=1000), False, ""),
    ("robots_check_status", sa.String(length=30), False, "not_checked"),
    ("robots_checked_at", sa.DateTime(timezone=True), True, None),
    ("robots_checked_path", sa.String(length=1000), True, None),
    ("robots_check_details", sa.Text(), False, ""),
    ("terms_reviewed_at", sa.DateTime(timezone=True), True, None),
    ("status_robots_target_url", sa.String(length=1000), False, ""),
    ("status_robots_check_status", sa.String(length=30), False, "not_checked"),
    ("status_robots_checked_at", sa.DateTime(timezone=True), True, None),
    ("status_robots_checked_path", sa.String(length=1000), True, None),
    ("status_robots_check_details", sa.Text(), False, ""),
)


def upgrade() -> None:
    """Create missing tables and add source-review fields to pre-Alembic SQLite files."""
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    inspector = sa.inspect(bind)
    if "job_sources" not in inspector.get_table_names():
        return

    existing = {
        column["name"] for column in inspector.get_columns("job_sources")
    }
    for name, column_type, nullable, server_default in _LEGACY_SOURCE_COLUMNS:
        if name not in existing:
            op.add_column(
                "job_sources",
                sa.Column(
                    name,
                    column_type,
                    nullable=nullable,
                    server_default=server_default,
                ),
            )


def downgrade() -> None:
    """Keep the adopted database intact; the baseline may contain user data."""
    # This first revision is an adoption marker. Dropping its tables would destroy
    # existing profiles, source reviews, vacancies and match history.
    pass
