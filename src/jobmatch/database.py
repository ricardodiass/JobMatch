"""SQLAlchemy engine, session and declarative base."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from jobmatch.config import settings


class Base(DeclarativeBase):
    """Base class for SQLAlchemy models."""


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

if settings.database_url.startswith("sqlite:///"):
    database_path = settings.database_url.removeprefix("sqlite:///")
    if database_path != ":memory:":
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Provide one database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_sqlite_source_review_columns(target_engine: Engine = engine) -> None:
    """Add source-review columns to SQLite databases created by earlier MVP versions."""
    if target_engine.dialect.name != "sqlite":
        return

    table_names = set(inspect(target_engine).get_table_names())
    if "job_sources" not in table_names:
        return

    existing_columns = {
        column["name"] for column in inspect(target_engine).get_columns("job_sources")
    }
    additions = {
        "robots_target_url": "VARCHAR(1000) NOT NULL DEFAULT ''",
        "robots_check_status": "VARCHAR(30) NOT NULL DEFAULT 'not_checked'",
        "robots_checked_at": "DATETIME",
        "robots_checked_path": "VARCHAR(1000)",
        "robots_check_details": "TEXT NOT NULL DEFAULT ''",
        "terms_reviewed_at": "DATETIME",
        "status_robots_target_url": "VARCHAR(1000) NOT NULL DEFAULT ''",
        "status_robots_check_status": "VARCHAR(30) NOT NULL DEFAULT 'not_checked'",
        "status_robots_checked_at": "DATETIME",
        "status_robots_checked_path": "VARCHAR(1000)",
        "status_robots_check_details": "TEXT NOT NULL DEFAULT ''",
    }
    missing_columns = [
        (name, definition)
        for name, definition in additions.items()
        if name not in existing_columns
    ]
    if not missing_columns:
        return

    with target_engine.begin() as connection:
        for name, definition in missing_columns:
            connection.execute(
                text(f'ALTER TABLE job_sources ADD COLUMN "{name}" {definition}')
            )


def init_db() -> None:
    """Create current tables and apply additive SQLite compatibility updates."""
    from jobmatch.models import (  # noqa: F401
        AvailabilityCheckRun,
        AutomationSettings,
        JobMatchResult,
        JobPosting,
        JobSource,
        Profile,
        SearchRun,
    )

    Base.metadata.create_all(bind=engine)
    ensure_sqlite_source_review_columns(engine)

    from jobmatch.models import AutomationSettings
    from jobmatch.services.source_catalog import seed_candidate_sources

    with SessionLocal() as session:
        seed_candidate_sources(session)
        if session.get(AutomationSettings, 1) is None:
            session.add(AutomationSettings(id=1, enabled=False))
        session.commit()
