"""Integration checks against a real PostgreSQL service in CI."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pytest import mark
from sqlalchemy import create_engine, inspect, text


POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = mark.skipif(
    not POSTGRES_URL,
    reason="TEST_POSTGRES_URL is only configured by the PostgreSQL CI job.",
)


def test_postgres_migrations_create_indexes_and_cursor_columns() -> None:
    assert POSTGRES_URL is not None
    project_root = Path(__file__).resolve().parents[1]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", POSTGRES_URL.replace("%", "%%"))

    command.upgrade(config, "head")
    engine = create_engine(POSTGRES_URL)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {"job_sources", "job_postings", "search_runs", "job_match_results"} <= tables

        columns = {column["name"] for column in inspector.get_columns("search_runs")}
        assert {
            "posting_ids",
            "not_seen_posting_ids",
            "collection_complete",
        } <= columns

        if "cursor_in" in columns:
            assert "cursor_out" in columns

        indexes = {index["name"] for index in inspector.get_indexes("search_runs")}
        assert {
            "ix_search_runs_created_at",
            "ix_search_runs_triggered_by_created_at",
            "ix_search_runs_source_created_at",
        } <= indexes

        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
        assert revision == ScriptDirectory.from_config(config).get_current_head()
    finally:
        engine.dispose()
