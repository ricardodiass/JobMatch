"""SQLAlchemy engine, session and declarative base."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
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


def init_db() -> None:
    """Create all current MVP tables for a fresh local database."""
    from jobmatch.models import (  # noqa: F401
        JobMatchResult,
        JobPosting,
        JobSource,
        Profile,
        SearchRun,
    )

    Base.metadata.create_all(bind=engine)

    from jobmatch.services.source_catalog import seed_candidate_sources

    with SessionLocal() as session:
        seed_candidate_sources(session)
        session.commit()
