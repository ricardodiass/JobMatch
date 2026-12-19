"""SQLAlchemy engine, session and Alembic-managed database initialization."""

from collections.abc import Generator
from pathlib import Path

from alembic import command
from alembic.config import Config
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

engine_options = {"connect_args": connect_args}
if not settings.database_url.startswith("sqlite"):
    engine_options.update(pool_pre_ping=True, pool_recycle=1800)
engine = create_engine(settings.database_url, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Provide one database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Apply versioned migrations and seed local defaults without replacing user settings."""
    from jobmatch import models  # noqa: F401
    from jobmatch.services.source_catalog import seed_candidate_sources

    project_root = Path(__file__).resolve().parents[2]
    alembic_config = Config(str(project_root / "alembic.ini"))
    alembic_config.set_main_option(
        "sqlalchemy.url",
        settings.database_url.replace("%", "%%"),
    )
    command.upgrade(alembic_config, "head")

    with SessionLocal() as session:
        seed_candidate_sources(session)
        if session.get(models.AutomationSettings, 1) is None:
            session.add(models.AutomationSettings(id=1, enabled=False))
        session.commit()
