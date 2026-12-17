#!/usr/bin/env bash
# Restore drill: prove an encrypted backup (scripts/backup.sh) actually
# restores, WITHOUT touching production. Decrypts into a temp directory,
# restores the database dump into a disposable PostgreSQL container (no
# published ports, no production volumes), verifies schema markers and row
# counts, lists the uploads archive, then removes everything it created.
#
# Usage:
#   scripts/restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]
#
#   --dry-run   check prerequisites and print the plan; decrypt/restore nothing
#   --keep      keep the disposable container for inspection (default: remove)
#
# Required environment:
#   ORAONE_BACKUP_PASSPHRASE_FILE  file holding the GPG passphrase (chmod 600)
#
# This script never connects to the production database and never writes to
# a production volume. The real restore procedure is in
# docs/operations/BACKUP-RESTORE.md. Secret values are never printed.

set -euo pipefail
umask 077

BACKUP_FILE=""
DRY_RUN=0
KEEP=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --keep) KEEP=1 ;;
    -*)
      echo "usage: restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]" >&2
      exit 2
      ;;
    *) BACKUP_FILE="$arg" ;;
  esac
done

PASSPHRASE_FILE="${ORAONE_BACKUP_PASSPHRASE_FILE:-}"
DRILL_CONTAINER="oraone-restore-drill-$$"
DRILL_IMAGE="pgvector/pgvector:pg16"
CHECK_TABLES="users agents conversations organizations"

log() { echo "[restore-drill] $*"; }
fail() {
  log "ERROR: $*"
  exit 1
}

[ -n "$BACKUP_FILE" ] || { echo "usage: restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]" >&2; exit 2; }
[ -f "$BACKUP_FILE" ] || fail "backup file not found: $BACKUP_FILE"
[ -n "$PASSPHRASE_FILE" ] || fail "ORAONE_BACKUP_PASSPHRASE_FILE is required"
for tool in docker gpg tar; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    if [ "$DRY_RUN" = "1" ]; then
      log "tool missing:    $tool (a real run would fail)"
    else
      fail "$tool is not on PATH"
    fi
  fi
done

if [ "$DRY_RUN" = "1" ]; then
  log "DRY RUN — nothing will be decrypted, restored or removed."
  log "backup file:     $BACKUP_FILE ($(du -h "$BACKUP_FILE" | cut -f1))"
  if [ -f "${BACKUP_FILE}.sha256" ]; then
    log "checksum sidecar: present (a real run verifies it first)"
  else
    log "checksum sidecar: absent (a real run proceeds without it)"
  fi
  [ -f "$PASSPHRASE_FILE" ] && log "passphrase file: present" || log "passphrase file: MISSING at $PASSPHRASE_FILE (a real run would fail)"
  log "would start:     disposable container $DRILL_CONTAINER from $DRILL_IMAGE (no published ports, no production volumes)"
  log "would restore:   database.dump into database 'oraone_drill' with pg_restore"
  log "would verify:    alembic_version revision, pgvector extension, row counts for: $CHECK_TABLES"
  log "would list:      oraone_uploads.tar.gz contents (count only, nothing extracted to production)"
  log "would remove:    the disposable container and temp files afterwards"
  exit 0
fi

[ -f "$PASSPHRASE_FILE" ] || fail "passphrase file not found: $PASSPHRASE_FILE"

# Verify the checksum sidecar when present (detects a truncated/corrupt copy
# before spending time on decryption).
if [ -f "${BACKUP_FILE}.sha256" ]; then
  log "verifying checksum sidecar"
  ( cd "$(dirname "$BACKUP_FILE")" && sha256sum -c "$(basename "$BACKUP_FILE").sha256" >/dev/null ) \
    || fail "checksum mismatch — this backup copy is corrupt"
fi

WORK="$(mktemp -d)"
cleanup() {
  rm -rf "$WORK"
  if [ "$KEEP" = "1" ]; then
    log "keeping disposable container $DRILL_CONTAINER for inspection (remove it manually)"
  else
    docker rm -f "$DRILL_CONTAINER" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

log "decrypting backup into a temp directory"
gpg --batch --yes --decrypt --passphrase-file "$PASSPHRASE_FILE" "$BACKUP_FILE" \
  | tar -xf - -C "$WORK" || fail "decryption/extraction failed (wrong passphrase or corrupt backup)"
[ -f "$WORK/database.dump" ] || fail "backup bundle has no database.dump"
if [ -f "$WORK/manifest.txt" ]; then
  log "manifest:"
  sed 's/^/  /' "$WORK/manifest.txt"
fi

log "starting disposable PostgreSQL container $DRILL_CONTAINER"
# Throwaway password for the disposable instance only; never leaves this host
# and the container publishes no ports.
DRILL_PASSWORD="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
docker run -d --name "$DRILL_CONTAINER" --network none \
  -e POSTGRES_USER=oraone_admin -e POSTGRES_PASSWORD="$DRILL_PASSWORD" \
  -e POSTGRES_DB=oraone_drill "$DRILL_IMAGE" >/dev/null

for _ in $(seq 1 30); do
  if docker exec "$DRILL_CONTAINER" pg_isready -U oraone_admin -d oraone_drill >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
docker exec "$DRILL_CONTAINER" pg_isready -U oraone_admin -d oraone_drill >/dev/null 2>&1 \
  || fail "disposable PostgreSQL did not become ready"

log "restoring dump into oraone_drill"
docker cp "$WORK/database.dump" "$DRILL_CONTAINER:/tmp/database.dump"
docker exec "$DRILL_CONTAINER" sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -U oraone_admin -d oraone_drill --no-owner --no-privileges /tmp/database.dump' \
  || fail "pg_restore failed"

psql_drill() {
  docker exec "$DRILL_CONTAINER" sh -c \
    "PGPASSWORD=\"\$POSTGRES_PASSWORD\" psql -U oraone_admin -d oraone_drill -tA -c \"$1\""
}

REVISION="$(psql_drill "SELECT version_num FROM alembic_version LIMIT 1" 2>/dev/null || echo "")"
[ -n "$REVISION" ] || fail "restored database has no alembic_version revision"
log "alembic revision: $REVISION"

VECTOR="$(psql_drill "SELECT count(*) FROM pg_extension WHERE extname='vector'" 2>/dev/null || echo 0)"
[ "$VECTOR" = "1" ] || fail "pgvector extension missing in restored database"
log "pgvector extension: present"

for table in $CHECK_TABLES; do
  count="$(psql_drill "SELECT count(*) FROM \"$table\"" 2>/dev/null || echo "missing")"
  [ "$count" != "missing" ] || fail "table $table missing in restored database"
  log "table $table: $count rows"
done

if [ -f "$WORK/oraone_uploads.tar.gz" ]; then
  uploads_count="$(tar -tzf "$WORK/oraone_uploads.tar.gz" | grep -vc '/$' || true)"
  log "uploads archive: $uploads_count files (listed only, not extracted)"
else
  log "uploads archive: absent from bundle (database-only backup?)"
fi

log "DRILL PASSED — backup restores and schema markers verify."
log "Record the date, backup file and alembic revision in docs/operations/BACKUP-RESTORE.md drill evidence."
