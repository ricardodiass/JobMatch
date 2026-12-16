from sqlalchemy import create_engine, inspect, text

from jobmatch.database import ensure_sqlite_source_review_columns


def test_legacy_sqlite_source_table_receives_review_columns() -> None:
    engine = create_engine("sqlite:///:memory:")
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

    ensure_sqlite_source_review_columns(engine)

    columns = {column["name"] for column in inspect(engine).get_columns("job_sources")}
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
            text("INSERT INTO job_sources (name) VALUES ('legacy-source')")
        )
        row = connection.execute(
            text(
                "SELECT robots_check_status, robots_check_details, "
                "status_robots_check_status, status_robots_check_details FROM job_sources"
            )
        ).one()

    assert row.robots_check_status == "not_checked"
    assert row.robots_check_details == ""
    assert row.status_robots_check_status == "not_checked"
    assert row.status_robots_check_details == ""
    engine.dispose()


def test_sqlite_source_migration_is_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE job_sources (id INTEGER PRIMARY KEY)"))

    ensure_sqlite_source_review_columns(engine)
    ensure_sqlite_source_review_columns(engine)

    columns = {column["name"] for column in inspect(engine).get_columns("job_sources")}
    assert "robots_target_url" in columns
    engine.dispose()
