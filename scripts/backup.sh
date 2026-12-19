#!/usr/bin/env bash
# Encrypted production backup: PostgreSQL dump + uploads volume + Caddy
# data/config volumes, bundled and GPG-symmetric-encrypted (AES-256).
#
# Usage:
#   scripts/backup.sh [--pre-deploy] [--dry-run]
#
#   --pre-deploy   name the file oraone-predeploy-<ts>.tar.gpg and apply the
#                  shorter pre-deploy retention. Called by
#                  scripts/deploy-remote.sh before a release swap/migration.
#   --dry-run      print the plan and check prerequisites; dump, encrypt,
#                  upload and delete nothing.
#
# Required environment (server only, never committed):
#   ORAONE_BACKUP_DIR              directory OUTSIDE the checkout, e.g. /var/backups/oraone
#   ORAONE_BACKUP_PASSPHRASE_FILE  root-readable file (chmod 600) outside the
#                                  checkout holding the GPG passphrase
# Optional:
#   ORAONE_HOME                    live copy directory (default /opt/oraone)
#   ORAONE_BACKUP_KEEP             scheduled backups to keep (default 14)
#   ORAONE_BACKUP_PREDEPLOY_KEEP   pre-deploy backups to keep (default 5)
#   ORAONE_BACKUP_POST_COMMAND     command run after success with the backup
#                                  path as $1 (e.g. an off-host copy). Nothing
#                                  is uploaded unless the operator sets this.
#   ORAONE_ALERT_WEBHOOK_URL       pinged with a small JSON status on success
#                                  and failure (dead-man's-switch style)
#
# Restore: scripts/restore-drill.sh proves a backup restores into a
# disposable database; the real restore procedure is in
# docs/operations/BACKUP-RESTORE.md. Secret values are never printed.

set -euo pipefail
umask 077

MODE="scheduled"
DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --pre-deploy) MODE="predeploy" ;;
    --dry-run) DRY_RUN=1 ;;
    *)
      echo "usage: backup.sh [--pre-deploy] [--dry-run]" >&2
      exit 2
      ;;
  esac
done

ORAONE_HOME="${ORAONE_HOME:-/opt/oraone}"
BACKUP_DIR="${ORAONE_BACKUP_DIR:-}"
PASSPHRASE_FILE="${ORAONE_BACKUP_PASSPHRASE_FILE:-}"
POSTGRES_CONTAINER="oraone-prod-postgres"
UPLOADS_VOLUME="oraone_uploads"
CADDY_DATA_VOLUME="oraone_caddy_data"
CADDY_CONFIG_VOLUME="oraone_caddy_config"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
if [ "$MODE" = "predeploy" ]; then
  PREFIX="oraone-predeploy"
  KEEP="${ORAONE_BACKUP_PREDEPLOY_KEEP:-5}"
else
  PREFIX="oraone-backup"
  KEEP="${ORAONE_BACKUP_KEEP:-14}"
fi
OUTPUT="${BACKUP_DIR}/${PREFIX}-${TIMESTAMP}.tar.gpg"

log() { echo "[backup] $*"; }

alert() {
  # $1 = ok|failed. Best-effort; never fails the backup.
  if [ -n "${ORAONE_ALERT_WEBHOOK_URL:-}" ] && [ "$DRY_RUN" = "0" ]; then
    curl -fsS --max-time 10 -H 'Content-Type: application/json' \
      -d "{\"event\":\"oraone_backup\",\"mode\":\"$MODE\",\"status\":\"$1\",\"timestamp\":\"$TIMESTAMP\"}" \
      "$ORAONE_ALERT_WEBHOOK_URL" >/dev/null 2>&1 || log "alert webhook ping failed (ignored)"
  fi
}

fail() {
  log "ERROR: $*"
  alert failed
  exit 1
}

# ── Prerequisites ────────────────────────────────────────────────────────────
[ -n "$BACKUP_DIR" ] || fail "ORAONE_BACKUP_DIR is required (directory outside the checkout)"
[ -n "$PASSPHRASE_FILE" ] || fail "ORAONE_BACKUP_PASSPHRASE_FILE is required (chmod 600, outside the checkout)"
# Tool checks are hard failures on a real run; in dry-run they are reported
# in the plan so the script can be validated on a machine without Docker.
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
  log "DRY RUN — nothing will be dumped, encrypted, uploaded or deleted."
  log "mode:            $MODE"
  log "would write:     $OUTPUT (mode 600) plus a .sha256 sidecar"
  log "would dump:      PostgreSQL database 'oraone' from container $POSTGRES_CONTAINER (pg_dump -Fc)"
  log "would archive:   volumes $UPLOADS_VOLUME, $CADDY_DATA_VOLUME, $CADDY_CONFIG_VOLUME"
  log "would encrypt:   gpg --symmetric --cipher-algo AES256 with passphrase file $PASSPHRASE_FILE"
  log "would keep:      newest $KEEP ${PREFIX}-*.tar.gpg files in $BACKUP_DIR"
  [ -f "$PASSPHRASE_FILE" ] && log "passphrase file: present" || log "passphrase file: MISSING at $PASSPHRASE_FILE (a real run would fail)"
  [ -d "$BACKUP_DIR" ] && log "backup dir:      present" || log "backup dir:      missing (a real run would create it)"
  if command -v docker >/dev/null 2>&1 && docker inspect -f '{{.State.Running}}' "$POSTGRES_CONTAINER" 2>/dev/null | grep -q true; then
    log "postgres:        container running"
  else
    log "postgres:        container NOT running (a real run would fail)"
  fi
  [ -n "${ORAONE_BACKUP_POST_COMMAND:-}" ] && log "post-command:    configured (would run with the backup path as \$1)" || log "post-command:    not configured (no off-host copy)"
  exit 0
fi

[ -f "$PASSPHRASE_FILE" ] || fail "passphrase file not found: $PASSPHRASE_FILE"
docker inspect -f '{{.State.Running}}' "$POSTGRES_CONTAINER" 2>/dev/null | grep -q true \
  || fail "postgres container $POSTGRES_CONTAINER is not running; refusing to back up"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR" 2>/dev/null || true

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# ── Dump + archive ───────────────────────────────────────────────────────────
log "dumping PostgreSQL database 'oraone' from $POSTGRES_CONTAINER"
# PGPASSWORD is read from the postgres container's own environment; the value
# never reaches this script, the host shell history, or any log.
docker exec "$POSTGRES_CONTAINER" sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U oraone_admin -d oraone --format=custom --no-owner --no-privileges' \
  >"$WORK/database.dump" || fail "pg_dump failed"
[ -s "$WORK/database.dump" ] || fail "pg_dump produced an empty file"

for volume in "$UPLOADS_VOLUME" "$CADDY_DATA_VOLUME" "$CADDY_CONFIG_VOLUME"; do
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    log "archiving volume $volume"
    docker run --rm -v "${volume}:/data:ro" -v "$WORK:/backup" alpine:3.21 \
      tar -czf "/backup/${volume}.tar.gz" -C /data . \
      || fail "archiving volume $volume failed"
  else
    log "volume $volume does not exist yet; recording it as empty"
    tar -czf "$WORK/${volume}.tar.gz" --files-from /dev/null
  fi
done

# Manifest: what this backup is, without any secret values.
{
  echo "created_utc=$TIMESTAMP"
  echo "mode=$MODE"
  echo "image_tag=$(cat "$ORAONE_HOME/.image-tag" 2>/dev/null || echo unknown)"
  echo "alembic_revision=$(docker exec "$POSTGRES_CONTAINER" sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" psql -U oraone_admin -d oraone -tA -c "SELECT version_num FROM alembic_version LIMIT 1"' \
    2>/dev/null || echo unknown)"
} >"$WORK/manifest.txt"

# ── Encrypt ──────────────────────────────────────────────────────────────────
log "encrypting bundle to $OUTPUT"
tar -cf - -C "$WORK" manifest.txt database.dump \
  "${UPLOADS_VOLUME}.tar.gz" "${CADDY_DATA_VOLUME}.tar.gz" "${CADDY_CONFIG_VOLUME}.tar.gz" \
  | gpg --batch --yes --symmetric --cipher-algo AES256 \
      --passphrase-file "$PASSPHRASE_FILE" --output "${OUTPUT}.tmp" \
  || fail "encryption failed"
chmod 600 "${OUTPUT}.tmp"
mv "${OUTPUT}.tmp" "$OUTPUT"
( cd "$BACKUP_DIR" && sha256sum "$(basename "$OUTPUT")" >"$(basename "$OUTPUT").sha256" )
chmod 600 "${OUTPUT}.sha256"
log "backup written: $OUTPUT ($(du -h "$OUTPUT" | cut -f1))"

# ── Retention (only this prefix, only in the backup dir) ────────────────────
# shellcheck disable=SC2012
ls -1t "$BACKUP_DIR/${PREFIX}"-*.tar.gpg 2>/dev/null | tail -n "+$((KEEP + 1))" | while read -r old; do
  log "retention: removing $old"
  rm -f "$old" "${old}.sha256"
done

# ── Optional off-host copy + alert ───────────────────────────────────────────
if [ -n "${ORAONE_BACKUP_POST_COMMAND:-}" ]; then
  log "running ORAONE_BACKUP_POST_COMMAND"
  bash -c "$ORAONE_BACKUP_POST_COMMAND" _ "$OUTPUT" || fail "post-command failed (backup itself is written)"
fi
alert ok
log "done"
