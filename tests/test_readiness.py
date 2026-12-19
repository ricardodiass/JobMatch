from sqlalchemy import create_engine, text

from jobmatch import database
from jobmatch.main import readiness


def test_readiness_reports_database_and_migration(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        )
        connection.execute(
            text(
                "INSERT INTO alembic_version (version_num) "
                "VALUES ('0004_scheduled_availability')"
            )
        )
    monkeypatch.setattr(database, "engine", engine)

    response = readiness()
    engine.dispose()

    assert response.status_code == 200
    assert b'"status":"ready"' in response.body
    assert b'"migration":"0004_scheduled_availability"' in response.body


def test_readiness_fails_closed_without_migration_table(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    monkeypatch.setattr(database, "engine", engine)

    response = readiness()
    engine.dispose()

    assert response.status_code == 503
    assert b'"status":"not_ready"' in response.body
