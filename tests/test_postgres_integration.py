"""Integration checks against a real PostgreSQL service in CI."""
# ruff: noqa: I001

import os
from pathlib import Path
from unittest import SkipTest

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text


POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
def test_postgres_migrations_create_indexes_and_cursor_columns() -> None:
    if not POSTGRES_URL:
        raise SkipTest(
            "TEST_POSTGRES_URL is only configured by the PostgreSQL CI job."
        )
    project_root = Path(__file__).resolve().parents[1]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", POSTGRES_URL.replace("%", "%%"))

    command.upgrade(config, "head")
    engine = create_engine(POSTGRES_URL)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {
            "job_sources",
            "job_postings",
            "search_runs",
            "job_match_results",
            "job_match_snapshots",
            "job_applications",
        } <= tables

        columns = {column["name"] for column in inspector.get_columns("search_runs")}
        assert {
            "posting_ids",
            "not_seen_posting_ids",
            "collection_complete",
        } <= columns

        if "cursor_in" in columns:
            assert "cursor_out" in columns

        application_columns = {
            column["name"] for column in inspector.get_columns("job_applications")
        }
        assert {"status", "notes"} <= application_columns
        if "priority" in application_columns:
            assert application_columns.issuperset({"priority"})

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
