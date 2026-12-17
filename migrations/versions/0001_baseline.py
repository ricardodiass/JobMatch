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

_LEGACY_SOURCE_COLUMNS = {
    "robots_target_url": sa.Column(
        "robots_target_url", sa.String(length=1000), nullable=False, server_default=""
    ),
    "robots_check_status": sa.Column(
        "robots_check_status",
        sa.String(length=30),
        nullable=False,
        server_default="not_checked",
    ),
    "robots_checked_at": sa.Column("robots_checked_at", sa.DateTime(timezone=True)),
    "robots_checked_path": sa.Column("robots_checked_path", sa.String(length=1000)),
    "robots_check_details": sa.Column(
        "robots_check_details", sa.Text(), nullable=False, server_default=""
    ),
    "terms_reviewed_at": sa.Column("terms_reviewed_at", sa.DateTime(timezone=True)),
    "status_robots_target_url": sa.Column(
        "status_robots_target_url", sa.String(length=1000), nullable=False, server_default=""
    ),
    "status_robots_check_status": sa.Column(
        "status_robots_check_status",
        sa.String(length=30),
        nullable=False,
        server_default="not_checked",
    ),
    "status_robots_checked_at": sa.Column(
        "status_robots_checked_at", sa.DateTime(timezone=True)
    ),
    "status_robots_checked_path": sa.Column(
        "status_robots_checked_path", sa.String(length=1000)
    ),
    "status_robots_check_details": sa.Column(
        "status_robots_check_details", sa.Text(), nullable=False, server_default=""
    ),
}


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
    for name, column in _LEGACY_SOURCE_COLUMNS.items():
        if name not in existing:
            op.add_column("job_sources", column.copy())


def downgrade() -> None:
    """Keep the adopted database intact; the baseline may contain user data."""
    # This first revision is an adoption marker. Dropping its tables would destroy
    # existing profiles, source reviews, vacancies and match history.
    pass
