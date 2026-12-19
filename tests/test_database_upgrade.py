from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG_PATH = PROJECT_ROOT / "alembic.ini"


def _config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_CONFIG_PATH))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def test_alembic_creates_current_jobmatch_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "jobmatch.db"
    database_url = f"sqlite:///{database_path}"

    command.upgrade(_config(database_url), "head")
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {
            "profiles",
            "job_sources",
            "job_postings",
            "search_runs",
            "automation_settings",
            "job_match_results",
            "job_match_snapshots",
            "job_applications",
            "availability_check_runs",
            "alembic_version",
        }.issubset(tables)
        columns = {
            column["name"] for column in inspect(engine).get_columns("job_sources")
        }
        assert "robots_target_url" in columns
        assert "status_robots_check_details" in columns
        search_run_columns = {
            column["name"] for column in inspect(engine).get_columns("search_runs")
        }
        assert {
            "posting_ids",
            "not_seen_posting_ids",
            "collection_complete",
            "cursor_in",
            "cursor_out",
        }.issubset(search_run_columns)
        application_columns = {
            column["name"]
            for column in inspect(engine).get_columns("job_applications")
        }
        assert "priority" in application_columns
        automation_columns = {
            column["name"]
            for column in inspect(engine).get_columns("automation_settings")
        }
        assert {
            "availability_auto_enabled",
            "last_availability_check_at",
            "availability_last_run_status",
            "availability_last_run_summary",
        }.issubset(automation_columns)
    finally:
        engine.dispose()


def test_alembic_adopts_legacy_sqlite_and_adds_source_review_columns(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "legacy.db"
    database_url = f"sqlite:///{database_path}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE job_sources (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(100) NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                """
                CREATE TABLE automation_settings (
                    id INTEGER PRIMARY KEY,
                    enabled BOOLEAN NOT NULL,
                    keywords JSON NOT NULL,
                    last_run_at DATETIME,
                    last_run_status VARCHAR(30) NOT NULL,
                    last_run_summary TEXT NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO automation_settings
                    (id, enabled, keywords, last_run_status, last_run_summary, updated_at)
                VALUES
                    (1, 1, '["python", "devops"]', 'completed', 'Busca antiga preservada',
                     CURRENT_TIMESTAMP)
                """
            )
        )
    engine.dispose()

    config = _config(database_url)
    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        columns = {
            column["name"] for column in inspect(engine).get_columns("job_sources")
        }
        assert {
            "robots_target_url",
            "robots_check_status",
            "robots_checked_at",
            "robots_checked_path",
            "robots_check_details",
            "terms_reviewed_at",
            "status_robots_target_url",
            "status_robots_check_status",
            "status_robots_checked_at",
            "status_robots_checked_path",
            "status_robots_check_details",
        }.issubset(columns)
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO job_sources (id, name) VALUES (1, 'legacy-source')")
            )
            row = connection.execute(
                text(
                    "SELECT robots_check_status, robots_check_details, "
                    "status_robots_check_status, status_robots_check_details "
                    "FROM job_sources WHERE id = 1"
                )
            ).one()
        assert row.robots_check_status == "not_checked"
        assert row.robots_check_details == ""
        assert row.status_robots_check_status == "not_checked"
        assert row.status_robots_check_details == ""
        with engine.connect() as connection:
            automation = connection.execute(
                text(
                    "SELECT enabled, keywords, availability_auto_enabled, "
                    "last_availability_check_at, availability_last_run_status, "
                    "availability_last_run_summary FROM automation_settings WHERE id = 1"
                )
            ).one()
        assert automation.enabled == 1
        assert automation.keywords == '["python", "devops"]'
        assert automation.availability_auto_enabled == 0
        assert automation.last_availability_check_at is None
        assert automation.availability_last_run_status == "never"
        assert automation.availability_last_run_summary == ""
    finally:
        engine.dispose()
