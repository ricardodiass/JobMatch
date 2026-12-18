from datetime import UTC, datetime
from pathlib import Path

import pytest
from scripts.migrate_sqlite_to_postgres import (
    MigrationError,
    _copy_automation_settings,
    _copy_sources,
    _install_staged_private_files,
    _make_backups,
    _normalize_row,
    _reject_symlinks,
    _sqlite_snapshot,
    _stage_private_files,
    _upgrade_sqlite_snapshot,
    _validate_target_empty,
)
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import AutomationSettings, JobSource, Profile


def _source(name: str, *, source_id: int | None = None) -> JobSource:
    values = {
        "name": name,
        "access_method": "api",
        "base_url": f"https://{name.lower().replace(' ', '-')}.example/api",
        "documentation_url": "https://example.com/docs",
        "terms_url": "https://example.com/terms",
        "robots_url": "https://example.com/robots.txt",
        "robots_target_url": "https://example.com/api/jobs",
        "compliance_status": "approved",
        "enabled": True,
    }
    if source_id is not None:
        values["id"] = source_id
    return JobSource(**values)


def test_sqlite_snapshot_preserves_source_database(tmp_path: Path) -> None:
    source_path = tmp_path / "jobmatch.db"
    backup_path = tmp_path / "backup.sqlite"
    engine = create_engine(f"sqlite:///{source_path}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)"
        )
        connection.exec_driver_sql("INSERT INTO sample (id, value) VALUES (1, 'preserved')")
    engine.dispose()

    _sqlite_snapshot(source_path, backup_path)

    source = create_engine(f"sqlite:///{source_path}")
    backup = create_engine(f"sqlite:///{backup_path}")
    try:
        with source.connect() as connection:
            assert (
                connection.exec_driver_sql("SELECT value FROM sample").scalar_one()
                == "preserved"
            )
        with backup.connect() as connection:
            assert (
                connection.exec_driver_sql("SELECT value FROM sample").scalar_one()
                == "preserved"
            )
    finally:
        source.dispose()
        backup.dispose()

    assert backup_path.stat().st_mode & 0o777 == 0o600


def test_backup_first_copies_database_and_private_files(tmp_path: Path) -> None:
    source_db = tmp_path / "source.db"
    engine = create_engine(f"sqlite:///{source_db}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE marker (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO marker (id) VALUES (7)")
    engine.dispose()

    private = tmp_path / "private"
    (private / "resumes").mkdir(parents=True)
    (private / "resumes" / "resume.pdf").write_bytes(b"%PDF-1.7 private test")
    (private / "profile.yaml").write_text("profile_status: approved\n", encoding="utf-8")
    backup_root = tmp_path / "backups"

    backup, sqlite_backup = _make_backups(
        source_sqlite=source_db,
        source_private=private,
        backup_root=backup_root,
    )

    assert sqlite_backup.is_file()
    assert (
        (backup / "private" / "resumes" / "resume.pdf").read_bytes()
        == b"%PDF-1.7 private test"
    )
    assert (backup / "private" / "profile.yaml").read_text(encoding="utf-8") == (
        "profile_status: approved\n"
    )
    assert source_db.is_file()
    assert (private / "resumes" / "resume.pdf").is_file()


def test_private_file_staging_installs_only_into_an_empty_destination(tmp_path: Path) -> None:
    source = tmp_path / "source-private"
    (source / "resumes").mkdir(parents=True)
    (source / "resumes" / "cv.pdf").write_bytes(b"private resume")
    (source / "profile.yaml").write_text("profile_status: approved\n", encoding="utf-8")
    target = tmp_path / "target-private"
    target.mkdir()

    staging = _stage_private_files(source, target)
    installed = _install_staged_private_files(staging, target)

    assert sorted(path.name for path in installed) == ["profile.yaml", "resumes"]
    assert (target / "resumes" / "cv.pdf").read_bytes() == b"private resume"
    assert (target / "profile.yaml").is_file()
    assert (target / "profile.yaml").stat().st_mode & 0o777 == 0o600
    assert not any(staging.iterdir())


def test_private_file_staging_refuses_to_overwrite_existing_files(tmp_path: Path) -> None:
    source = tmp_path / "source-private"
    source.mkdir()
    (source / "resume.pdf").write_bytes(b"new resume")
    target = tmp_path / "target-private"
    target.mkdir()
    (target / "existing.txt").write_text("do not overwrite", encoding="utf-8")

    with pytest.raises(MigrationError, match="não está vazio"):
        _stage_private_files(source, target)

    assert (target / "existing.txt").read_text(encoding="utf-8") == "do not overwrite"


def test_install_failure_removes_files_already_moved(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    target = tmp_path / "target"
    staging.mkdir()
    target.mkdir()
    (staging / "a-new.txt").write_text("new", encoding="utf-8")
    (staging / "z-existing.txt").write_text("collision", encoding="utf-8")
    (target / "z-existing.txt").write_text("keep", encoding="utf-8")

    with pytest.raises(MigrationError, match="já existe"):
        _install_staged_private_files(staging, target)

    assert not (target / "a-new.txt").exists()
    assert (target / "z-existing.txt").read_text(encoding="utf-8") == "keep"


def test_private_data_symlinks_are_rejected(tmp_path: Path) -> None:
    private = tmp_path / "private"
    private.mkdir()
    (private / "real.txt").write_text("safe", encoding="utf-8")
    (private / "link.txt").symlink_to(private / "real.txt")

    with pytest.raises(MigrationError, match="Symlink"):
        _reject_symlinks(private)


def test_target_database_must_not_contain_user_data() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            session.add(
                Profile(
                    github_url="https://github.com/example",
                    career_goal="DevOps",
                    desired_level="junior",
                    work_mode="remoto",
                    locations="Brasil",
                    priorities="Linux",
                    resume_original_name="cv.pdf",
                    resume_stored_name="cv.pdf",
                    review_status="approved",
                )
            )
            session.commit()
        with engine.begin() as connection:
            with pytest.raises(MigrationError, match="dados de usuário"):
                _validate_target_empty(connection, Base.metadata)
    finally:
        engine.dispose()


def test_source_rows_merge_by_name_and_remap_ids() -> None:
    source_engine = create_engine("sqlite://")
    target_engine = create_engine("sqlite://")
    Base.metadata.create_all(source_engine)
    Base.metadata.create_all(target_engine)
    try:
        with Session(source_engine) as session:
            session.add(_source("Jobicy", source_id=17))
            session.commit()
        with Session(target_engine) as session:
            session.add(_source("Jobicy", source_id=1))
            session.add(_source("Remote OK", source_id=2))
            session.commit()

        table = Base.metadata.tables["job_sources"]
        with source_engine.connect() as source_connection:
            with target_engine.begin() as target_connection:
                id_map = _copy_sources(source_connection, target_connection, table)

        assert id_map == {17: 1}
        with target_engine.connect() as connection:
            rows = connection.execute(select(table)).mappings().all()
        assert {row["name"] for row in rows} == {"Jobicy", "Remote OK"}
        jobicy = next(row for row in rows if row["name"] == "Jobicy")
        assert jobicy["enabled"] is True
        assert jobicy["compliance_status"] == "approved"
    finally:
        source_engine.dispose()
        target_engine.dispose()


def test_automation_preferences_replace_only_the_seeded_singleton() -> None:
    source_engine = create_engine("sqlite://")
    target_engine = create_engine("sqlite://")
    Base.metadata.create_all(source_engine)
    Base.metadata.create_all(target_engine)
    try:
        with Session(source_engine) as session:
            session.add(
                AutomationSettings(
                    id=1,
                    enabled=True,
                    keywords=["python", "devops"],
                    availability_auto_enabled=True,
                )
            )
            session.commit()
        with Session(target_engine) as session:
            session.add(AutomationSettings(id=1, enabled=False))
            session.commit()

        table = Base.metadata.tables["automation_settings"]
        with source_engine.connect() as source_connection:
            with target_engine.begin() as target_connection:
                _copy_automation_settings(
                    source_connection,
                    target_connection,
                    table,
                )

        with target_engine.connect() as connection:
            row = connection.execute(select(table)).mappings().one()
        assert row["enabled"] is True
        assert row["keywords"] == ["python", "devops"]
        assert row["availability_auto_enabled"] is True
    finally:
        source_engine.dispose()
        target_engine.dispose()


def test_sqlite_timezone_values_are_normalized_to_utc() -> None:
    table = Base.metadata.tables["profiles"]
    naive = datetime(2026, 12, 18, 12, 0)

    row = _normalize_row({"created_at": naive}, table)

    assert row["created_at"].tzinfo == UTC
    assert row["created_at"].hour == 12


def test_legacy_schema_upgrade_operates_only_on_a_copy(tmp_path: Path) -> None:
    source_path = tmp_path / "legacy.sqlite"
    source_engine = create_engine(f"sqlite:///{source_path}")
    Base.metadata.create_all(source_engine)
    with Session(source_engine) as session:
        session.add(
            Profile(
                github_url="https://github.com/example",
                career_goal="DevOps",
                desired_level="junior",
                work_mode="remoto",
                locations="Brasil",
                priorities="Linux",
                resume_original_name="cv.pdf",
                resume_stored_name="cv.pdf",
                review_status="approved",
            )
        )
        session.commit()
    source_engine.dispose()

    project_root = Path(__file__).resolve().parents[1]
    staging_engine = _upgrade_sqlite_snapshot(
        source_path,
        project_root=project_root,
    )
    try:
        with staging_engine.connect() as connection:
            version = connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one()
            profile_count = connection.exec_driver_sql(
                "SELECT COUNT(*) FROM profiles"
            ).scalar_one()
        assert version
        assert profile_count == 1
    finally:
        staging_engine.dispose()

    original_engine = create_engine(f"sqlite:///{source_path}")
    try:
        with original_engine.connect() as connection:
            tables = set(connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).scalars())
            profile_count = connection.exec_driver_sql(
                "SELECT COUNT(*) FROM profiles"
            ).scalar_one()
        assert "alembic_version" not in tables
        assert profile_count == 1
    finally:
        original_engine.dispose()
