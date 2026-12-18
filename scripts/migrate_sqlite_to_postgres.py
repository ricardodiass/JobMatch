"""Safely migrate a local JobMatch SQLite database and private files to PostgreSQL."""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urlsplit

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, create_engine, func, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.sql.schema import Table
from sqlalchemy.sql.sqltypes import DateTime

from jobmatch import models  # noqa: F401
from jobmatch.database import Base

TABLE_ORDER = (
    "profiles",
    "job_sources",
    "job_postings",
    "automation_settings",
    "search_runs",
    "search_batches",
    "availability_check_runs",
    "job_applications",
    "job_match_results",
)
SAFE_PRESEEDED_TABLES = {"job_sources", "automation_settings"}


class MigrationError(RuntimeError):
    """Raised when migration preconditions or data validation fail."""


def _secure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)


def _reject_symlinks(root: Path) -> None:
    if root.is_symlink():
        raise MigrationError(f"Symlink não permitido no caminho: {root}")
    if root.is_dir():
        for item in root.rglob("*"):
            if item.is_symlink():
                raise MigrationError(
                    f"Symlink encontrado em dados privados: {item}"
                )


def _secure_tree(root: Path) -> None:
    for item in [root, *root.rglob("*")]:
        if item.is_dir():
            item.chmod(0o700)
        elif item.is_file():
            item.chmod(0o600)


def _private_statistics(root: Path) -> tuple[int, int]:
    if not root.exists():
        return 0, 0
    files = [item for item in root.rglob("*") if item.is_file()]
    return len(files), sum(item.stat().st_size for item in files)


def _sqlite_snapshot(source: Path, destination: Path) -> None:
    source_uri = f"file:{source.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(source_uri, uri=True) as source_connection:
        with sqlite3.connect(destination) as backup_connection:
            source_connection.backup(backup_connection)
            integrity = backup_connection.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise MigrationError("A verificação de integridade do SQLite falhou.")
    destination.chmod(0o600)


def _alembic_config(project_root: Path, database_url: str) -> Config:
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def _upgrade_sqlite_snapshot(
    snapshot: Path,
    *,
    project_root: Path,
) -> Engine:
    working_copy = snapshot.with_name("jobmatch-staging-upgraded.sqlite")
    shutil.copy2(snapshot, working_copy)
    working_copy.chmod(0o600)
    database_url = f"sqlite:///{working_copy}"
    command.upgrade(
        _alembic_config(project_root, database_url),
        "head",
    )
    engine = create_engine(database_url)
    with engine.connect() as connection:
        issues = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
        if issues:
            engine.dispose()
            raise MigrationError(
                f"O SQLite contém {len(issues)} referência(s) estrangeira(s) inválida(s)."
            )
        version = connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).scalar_one_or_none()
        if not version:
            engine.dispose()
            raise MigrationError("Não foi possível validar a revisão Alembic do SQLite.")
    return engine


def _target_schema(
    database_url: str,
    *,
    project_root: Path,
) -> Engine:
    if not database_url.startswith(("postgresql://", "postgresql+psycopg://")):
        raise MigrationError("O destino precisa ser PostgreSQL usando Psycopg.")
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        # Refuse an already-used destination before Alembic can change its schema.
        with engine.connect() as connection:
            existing_tables = set(
                connection.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = current_schema()"
                    )
                ).scalars()
            )
            known_tables = set(Base.metadata.tables) | {"alembic_version"}
            unexpected = existing_tables - known_tables
            if unexpected:
                raise MigrationError(
                    "O PostgreSQL contém tabelas fora do schema JobMatch: "
                    + ", ".join(sorted(unexpected))
                )
            for table_name in existing_tables & set(Base.metadata.tables):
                if table_name in SAFE_PRESEEDED_TABLES:
                    continue
                table = Base.metadata.tables[table_name]
                if _row_count(connection, table):
                    raise MigrationError(
                        f"O PostgreSQL já contém dados de usuário em {table_name}; "
                        "a migração não alterou o schema."
                    )
            for table_name, maximum in (("job_sources", 100), ("automation_settings", 1)):
                if table_name in existing_tables:
                    table = Base.metadata.tables[table_name]
                    if _row_count(connection, table) > maximum:
                        raise MigrationError(
                            f"O PostgreSQL contém registros inesperados em {table_name}."
                        )

        command.upgrade(_alembic_config(project_root, database_url), "head")
        with engine.connect() as connection:
            tables = set(connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = current_schema()"
                )
            ).scalars())
            expected = set(Base.metadata.tables) | {"alembic_version"}
            missing = expected - tables
            if missing:
                raise MigrationError(
                    "O schema PostgreSQL está incompleto: "
                    + ", ".join(sorted(missing))
                )
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
            if not revision:
                raise MigrationError("O PostgreSQL não possui versão Alembic aplicada.")
        return engine
    except Exception:
        engine.dispose()
        raise


def _table(metadata: MetaData, name: str) -> Table:
    try:
        return metadata.tables[name]
    except KeyError as exc:
        raise MigrationError(f"Tabela obrigatória não encontrada: {name}") from exc


def _row_count(connection: Connection, table: Table) -> int:
    return int(connection.execute(select(func.count()).select_from(table)).scalar_one())


def _validate_target_empty(connection: Connection, metadata: MetaData) -> None:
    populated: list[str] = []
    for name in TABLE_ORDER:
        table = _table(metadata, name)
        count = _row_count(connection, table)
        if count and name not in SAFE_PRESEEDED_TABLES:
            populated.append(f"{name} ({count})")
    if populated:
        raise MigrationError(
            "O PostgreSQL de destino já contém dados de usuário. "
            "A migração foi interrompida para evitar mesclagem ou sobrescrita: "
            + ", ".join(populated)
        )
    source_count = _row_count(connection, _table(metadata, "job_sources"))
    automation_count = _row_count(
        connection, _table(metadata, "automation_settings")
    )
    if source_count > 100 or automation_count > 1:
        raise MigrationError(
            "O destino contém registros inesperados no catálogo de fontes ou automação."
        )


def _normalize_row(row: dict[str, Any], table: Table) -> dict[str, Any]:
    normalized = dict(row)
    for column in table.columns:
        value = normalized.get(column.name)
        if (
            isinstance(column.type, DateTime)
            and column.type.timezone
            and isinstance(value, datetime)
            and value.tzinfo is None
        ):
            normalized[column.name] = value.replace(tzinfo=UTC)
    return normalized


def _copy_sources(
    source_connection: Connection,
    target_connection: Connection,
    table: Table,
) -> dict[int, int]:
    source_rows = source_connection.execute(select(table)).mappings().all()
    target_rows = target_connection.execute(select(table)).mappings().all()
    target_by_name = {row["name"]: dict(row) for row in target_rows}
    id_map: dict[int, int] = {}

    for source_row in source_rows:
        row = _normalize_row(dict(source_row), table)
        source_id = int(row["id"])
        existing = target_by_name.get(row["name"])
        if existing is not None:
            target_id = int(existing["id"])
            values = {key: value for key, value in row.items() if key != "id"}
            target_connection.execute(
                update(table).where(table.c.id == target_id).values(**values)
            )
            id_map[source_id] = target_id
            continue

        collision = target_connection.execute(
            select(table.c.id).where(table.c.id == source_id)
        ).scalar_one_or_none()
        if collision is not None:
            row.pop("id")
        result = target_connection.execute(
            table.insert().values(**row).returning(table.c.id)
        )
        id_map[source_id] = int(result.scalar_one())

    return id_map


def _copy_automation_settings(
    source_connection: Connection,
    target_connection: Connection,
    table: Table,
) -> None:
    source_rows = source_connection.execute(select(table)).mappings().all()
    if len(source_rows) > 1:
        raise MigrationError(
            "O SQLite contém mais de uma configuração de automação; "
            "o modelo espera um único registro."
        )
    if not source_rows:
        return

    row = _normalize_row(dict(source_rows[0]), table)
    existing = target_connection.execute(select(table.c.id)).scalars().all()
    if len(existing) > 1:
        raise MigrationError(
            "O PostgreSQL contém mais de uma configuração de automação."
        )
    if existing:
        target_id = existing[0]
        values = {key: value for key, value in row.items() if key != "id"}
        target_connection.execute(
            update(table).where(table.c.id == target_id).values(**values)
        )
    else:
        target_connection.execute(table.insert().values(**row))


def _copy_data(
    source_engine: Engine,
    target_engine: Engine,
    *,
    private_staging: Path,
    target_private: Path,
) -> dict[str, int]:
    """Copy database rows and private files as one recoverable operation."""
    source_metadata = Base.metadata
    target_metadata = Base.metadata
    counts: dict[str, int] = {}
    installed_files: list[Path] = []

    try:
        with source_engine.connect() as source_connection:
            with target_engine.begin() as target_connection:
                _validate_target_empty(target_connection, target_metadata)

                sources = _table(source_metadata, "job_sources")
                source_id_map = _copy_sources(
                    source_connection,
                    target_connection,
                    sources,
                )
                counts["job_sources"] = len(source_id_map)

                automation = _table(source_metadata, "automation_settings")
                _copy_automation_settings(
                    source_connection,
                    target_connection,
                    automation,
                )
                counts["automation_settings"] = _row_count(
                    source_connection,
                    automation,
                )

                deferred_duplicates: list[tuple[int, int]] = []
                for table_name in TABLE_ORDER:
                    if table_name in SAFE_PRESEEDED_TABLES:
                        continue
                    table = _table(source_metadata, table_name)
                    rows = source_connection.execute(select(table)).mappings().all()
                    prepared: list[dict[str, Any]] = []

                    for source_row in rows:
                        row = _normalize_row(dict(source_row), table)
                        if table_name in {
                            "job_postings",
                            "search_runs",
                            "availability_check_runs",
                        }:
                            source_id = row.get("source_id")
                            if source_id is not None:
                                try:
                                    row["source_id"] = source_id_map[int(source_id)]
                                except KeyError as exc:
                                    raise MigrationError(
                                        f"Registro em {table_name} referencia uma fonte ausente."
                                    ) from exc

                        if table_name == "job_postings":
                            duplicate_of_id = row.get("duplicate_of_id")
                            if duplicate_of_id is not None:
                                deferred_duplicates.append(
                                    (int(row["id"]), int(duplicate_of_id))
                                )
                                row["duplicate_of_id"] = None
                        prepared.append(row)

                    if prepared:
                        target_connection.execute(table.insert(), prepared)
                    counts[table_name] = len(prepared)

                postings = _table(target_metadata, "job_postings")
                for posting_id, duplicate_id in deferred_duplicates:
                    target_connection.execute(
                        update(postings)
                        .where(postings.c.id == posting_id)
                        .values(duplicate_of_id=duplicate_id)
                    )

                for table_name in TABLE_ORDER:
                    if table_name in SAFE_PRESEEDED_TABLES:
                        continue
                    target_count = _row_count(
                        target_connection,
                        _table(target_metadata, table_name),
                    )
                    if target_count != counts[table_name]:
                        raise MigrationError(
                            f"Validação de contagem falhou em {table_name}: "
                            f"esperados {counts[table_name]}, encontrados {target_count}."
                        )
                if len(source_id_map) != _row_count(
                    source_connection,
                    sources,
                ):
                    raise MigrationError(
                        "Nem todas as fontes de origem foram associadas ao PostgreSQL."
                    )

                _sync_postgres_sequences(target_connection, target_metadata)
                installed_files = _install_staged_private_files(
                    private_staging,
                    target_private,
                )
    except Exception:
        _remove_installed_files(installed_files)
        raise

    return counts


def _sync_postgres_sequences(
    connection: Connection,
    metadata: MetaData,
) -> None:
    for table in metadata.tables.values():
        primary_key = list(table.primary_key.columns)
        if len(primary_key) != 1:
            continue
        column = primary_key[0]
        max_id = connection.execute(select(func.max(column))).scalar_one()
        sequence = connection.execute(
            text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
            {"table_name": table.name, "column_name": column.name},
        ).scalar_one_or_none()
        if not sequence:
            continue
        if max_id is None:
            connection.execute(
                text("SELECT setval(CAST(:sequence AS regclass), 1, false)"),
                {"sequence": sequence},
            )
        else:
            connection.execute(
                text("SELECT setval(CAST(:sequence AS regclass), :value, true)"),
                {"sequence": sequence, "value": int(max_id)},
            )


def _stage_private_files(source_private: Path, target_private: Path) -> Path:
    _reject_symlinks(source_private)
    if target_private.exists():
        if not target_private.is_dir():
            raise MigrationError("O destino dos arquivos privados não é um diretório.")
        if any(target_private.iterdir()):
            raise MigrationError(
                "O volume de arquivos privados do PostgreSQL não está vazio. "
                "A migração foi interrompida para não sobrescrever arquivos."
            )
    else:
        _secure_directory(target_private)

    staging = target_private / f".jobmatch-migration-{uuid.uuid4().hex}"
    staging.mkdir(mode=0o700)
    try:
        for item in source_private.iterdir():
            destination = staging / item.name
            if item.is_dir():
                shutil.copytree(item, destination, copy_function=shutil.copy2)
            else:
                shutil.copy2(item, destination)
        _secure_tree(staging)
        return staging
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _install_staged_private_files(
    staging: Path,
    target_private: Path,
) -> list[Path]:
    installed: list[Path] = []
    try:
        for item in sorted(staging.iterdir(), key=lambda candidate: candidate.name):
            destination = target_private / item.name
            if destination.exists():
                raise MigrationError(
                    f"Arquivo já existe no volume privado de destino: {destination.name}"
                )
            os.replace(item, destination)
            installed.append(destination)
        _secure_tree(target_private)
        return installed
    except Exception:
        _remove_installed_files(installed)
        raise


def _remove_installed_files(paths: list[Path]) -> None:
    for path in reversed(paths):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            path.unlink(missing_ok=True)


def _make_backups(
    *,
    source_sqlite: Path,
    source_private: Path,
    backup_root: Path,
) -> tuple[Path, Path]:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup = backup_root / f"jobmatch-migration-{timestamp}"
    _secure_directory(backup_root)
    backup.mkdir(mode=0o700, exist_ok=False)
    backup.chmod(0o700)
    sqlite_backup = backup / "jobmatch-original.sqlite"
    private_backup = backup / "private"

    _sqlite_snapshot(source_sqlite, sqlite_backup)
    sqlite_backup.chmod(0o600)
    _reject_symlinks(source_private)
    shutil.copytree(source_private, private_backup, copy_function=shutil.copy2)
    _secure_tree(private_backup)
    return backup, sqlite_backup


def _mask_database_url(database_url: str) -> str:
    parsed = urlsplit(database_url)
    hostname = parsed.hostname or "postgresql"
    port = f":{parsed.port}" if parsed.port else ""
    database_name = parsed.path.lstrip("/")
    return f"{parsed.scheme}://{hostname}{port}/{database_name}"


def _dry_run(
    *,
    source_sqlite: Path,
    source_private: Path,
    target_private: Path,
    database_url: str,
    project_root: Path,
) -> None:
    """Validate source data and target capacity without changing either database."""
    with TemporaryDirectory(prefix="jobmatch-migration-check-") as temporary:
        snapshot = Path(temporary) / "jobmatch-check.sqlite"
        _sqlite_snapshot(source_sqlite, snapshot)
        source_engine = _upgrade_sqlite_snapshot(
            snapshot,
            project_root=project_root,
        )
        try:
            with source_engine.connect() as connection:
                source_counts = {
                    table_name: _row_count(connection, _table(Base.metadata, table_name))
                    for table_name in TABLE_ORDER
                }
        finally:
            source_engine.dispose()

    target_engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with target_engine.connect() as connection:
            table_names = set(
                connection.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = current_schema()"
                    )
                ).scalars()
            )
            managed_tables = set(Base.metadata.tables)
            existing_managed = table_names & managed_tables
            if existing_managed and existing_managed != managed_tables:
                missing = managed_tables - existing_managed
                raise MigrationError(
                    "O schema PostgreSQL está parcialmente criado. Tabelas ausentes: "
                    + ", ".join(sorted(missing))
                )
            if existing_managed == managed_tables:
                _validate_target_empty(connection, Base.metadata)
            elif table_names:
                raise MigrationError(
                    "O banco PostgreSQL contém um schema parcial ou tabelas não reconhecidas; "
                    "use um banco exclusivo para a migração."
                )
    finally:
        target_engine.dispose()

    if target_private.exists():
        if not target_private.is_dir() or any(target_private.iterdir()):
            raise MigrationError(
                "O volume privado de destino não está vazio ou não é um diretório."
            )
    file_count, file_bytes = _private_statistics(source_private)
    print("PLANO DE MIGRAÇÃO — validação concluída; nenhum dado foi gravado.")
    print(f"SQLite de origem: {source_sqlite}")
    print(f"PostgreSQL de destino: {_mask_database_url(database_url)}")
    print("Registros na origem:")
    for table_name in TABLE_ORDER:
        print(f"  {table_name}: {source_counts[table_name]}")
    print(f"Arquivos privados: {file_count} ({file_bytes} bytes)")
    print(f"Volume privado de destino: {target_private} (vazio)")
    print("O comando com --apply fará backup antes de iniciar a gravação.")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Migra registros SQLite e arquivos privados para um PostgreSQL vazio, "
            "criando backups antes da gravação."
        )
    )
    parser.add_argument("--sqlite", type=Path, required=True, help="Banco SQLite de origem.")
    parser.add_argument(
        "--private-dir",
        type=Path,
        required=True,
        help="Diretório data/private da instalação local.",
    )
    parser.add_argument(
        "--target-url",
        default=os.environ.get("DATABASE_URL", ""),
        help="URL PostgreSQL de destino (ou DATABASE_URL no ambiente).",
    )
    parser.add_argument(
        "--target-private-dir",
        type=Path,
        default=Path(os.environ.get("STORAGE_DIR", "data/private")),
        help="Volume data/private montado na instalação de destino.",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=Path("migration-backups"),
        help="Diretório local protegido onde serão criados os backups.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Executa a migração. Sem esta opção, apenas valida e mostra o plano.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    source_sqlite_input = args.sqlite.expanduser()
    source_private_input = args.private_dir.expanduser()
    target_private_input = args.target_private_dir.expanduser()
    backup_root_input = args.backup_dir.expanduser()
    if (
        source_sqlite_input.is_symlink()
        or source_private_input.is_symlink()
        or target_private_input.is_symlink()
        or backup_root_input.is_symlink()
    ):
        raise MigrationError("Os caminhos de dados e backup não podem ser symlinks.")

    source_sqlite = source_sqlite_input.resolve()
    source_private = source_private_input.resolve()
    target_private = target_private_input.resolve()
    backup_root = backup_root_input.resolve()
    database_url = str(args.target_url).strip()
    project_root = Path(__file__).resolve().parents[1]

    if not source_sqlite.is_file():
        raise MigrationError("O arquivo SQLite de origem não foi encontrado.")
    if not source_private.is_dir():
        raise MigrationError("O diretório privado de origem não foi encontrado.")
    if target_private.is_symlink() or backup_root.is_symlink():
        raise MigrationError("O destino de arquivos ou backup não pode ser symlink.")

    def overlaps(first: Path, second: Path) -> bool:
        return first == second or first in second.parents or second in first.parents

    if overlaps(source_private, target_private):
        raise MigrationError(
            "A origem e o destino dos arquivos privados precisam ser diretórios distintos."
        )
    if overlaps(source_private, backup_root) or overlaps(target_private, backup_root):
        raise MigrationError(
            "O diretório de backup deve ficar fora das árvores de dados de origem e destino."
        )
    if target_private in source_sqlite.parents:
        raise MigrationError("O arquivo SQLite não pode ficar dentro do volume de destino.")
    if not database_url:
        raise MigrationError("Informe --target-url ou configure DATABASE_URL.")
    if not database_url.startswith(("postgresql://", "postgresql+psycopg://")):
        raise MigrationError("O destino precisa ser PostgreSQL usando Psycopg.")
    _reject_symlinks(source_private)

    private_file_count, private_bytes = _private_statistics(source_private)
    if not args.apply:
        _dry_run(
            source_sqlite=source_sqlite,
            source_private=source_private,
            target_private=target_private,
            database_url=database_url,
            project_root=project_root,
        )
        return 0

    backup, sqlite_backup = _make_backups(
        source_sqlite=source_sqlite,
        source_private=source_private,
        backup_root=backup_root,
    )
    print(f"Backup local criado em: {backup}")

    source_engine: Engine | None = None
    target_engine: Engine | None = None
    staging: Path | None = None
    try:
        source_engine = _upgrade_sqlite_snapshot(
            sqlite_backup,
            project_root=project_root,
        )
        target_engine = _target_schema(database_url, project_root=project_root)
        staging = _stage_private_files(source_private, target_private)

        counts = _copy_data(
            source_engine,
            target_engine,
            private_staging=staging,
            target_private=target_private,
        )
        shutil.rmtree(staging, ignore_errors=True)
        staging = None

        print("Migração concluída. Registros importados:")
        for table_name in TABLE_ORDER:
            print(f"  {table_name}: {counts.get(table_name, 0)}")
        print(f"Arquivos privados copiados: {private_file_count}")
        print(f"Backup de recuperação: {backup}")
        print(
            "O SQLite e os arquivos originais não foram modificados. "
            "Valide o destino antes de voltar a iniciar o app."
        )
        return 0
    except Exception:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        if source_engine is not None:
            source_engine.dispose()
        if target_engine is not None:
            target_engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MigrationError as exc:
        print(f"ERRO DE MIGRAÇÃO: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except Exception as exc:
        print(
            "ERRO DE MIGRAÇÃO: operação cancelada. "
            f"Tipo do erro: {exc.__class__.__name__}. "
            "Consulte os logs do PostgreSQL e mantenha os backups.",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
