#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ENV_FILE="${JOBMATCH_ENV_FILE:-.env.docker}"
BACKUP_ROOT="${1:-$PWD/backups}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Arquivo de ambiente não encontrado: $ENV_FILE" >&2
  echo "Defina JOBMATCH_ENV_FILE ou execute na pasta do projeto." >&2
  exit 1
fi

mkdir -p "$BACKUP_ROOT"
chmod 700 "$BACKUP_ROOT"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
STAGING="$(mktemp -d "$BACKUP_ROOT/.jobmatch-backup.XXXXXX")"
trap 'rm -rf "$STAGING"' EXIT

COMPOSE=(docker compose --env-file "$ENV_FILE")

"${COMPOSE[@]}" exec -T db sh -c \
  'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip -9 > "$STAGING/database.sql.gz"

"${COMPOSE[@]}" exec -T app python -c \
  'import sys, tarfile; archive = tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz"); archive.add("/app/data/private", arcname="private"); archive.close()' \
  > "$STAGING/private-files.tar.gz"

(
  cd "$STAGING"
  sha256sum database.sql.gz private-files.tar.gz > SHA256SUMS
)
chmod 600 "$STAGING"/*
mv "$STAGING" "$BACKUP_ROOT/$STAMP"
trap - EXIT

echo "Backup criado em: $BACKUP_ROOT/$STAMP"
echo "Arquivos: database.sql.gz, private-files.tar.gz e SHA256SUMS"
echo "Mantenha esta pasta em armazenamento criptografado e com acesso restrito."
