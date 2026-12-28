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
#                  upload and delete nothing. Exits non-zero when a
#                  prerequisite a real run needs is missing or unsafe.
#
# Required environment (server only, never committed):
#   ORAONE_BACKUP_DIR              absolute directory OUTSIDE the live copy,
#                                  e.g. /var/backups/oraone
#   ORAONE_BACKUP_PASSPHRASE_FILE  absolute path to a file (chmod 600, no
#                                  group/other access) outside the live copy
#                                  and outside the backup directory, holding
#                                  the GPG passphrase
# Optional:
#   ORAONE_HOME                    live copy directory (default /srv/apps/oraone/app)
#   ORAONE_BACKUP_KEEP             scheduled backups to keep, 1-10000
#                                  (default 14)
#   ORAONE_BACKUP_PREDEPLOY_KEEP   pre-deploy backups to keep, 1-10000
#                                  (default 5)
#   ORAONE_BACKUP_POST_COMMAND     command run after the backup and its
#                                  checksum are written, with the backup
#                                  path as $1 (e.g. an off-host copy).
#                                  Retention runs only after it succeeds.
#                                  Nothing is uploaded unless the operator
#                                  sets this.
#   ORAONE_ALERT_WEBHOOK_URL       pinged with a small JSON status on success
#                                  and failure (dead-man's-switch style)
#   ORAONE_BACKUP_STATUS_URL       app endpoint that records each run for
#                                  the Super Admin console, e.g.
#                                  https://oraone.in/api/internal/backup-status
#   ORAONE_BACKUP_STATUS_TOKEN     shared recording token (at least 32
#                                  characters; same value as the backend's).
#                                  Sent in a header via curl stdin config,
#                                  never in the argument list. Both must be
#                                  set to record; recording is best-effort
#                                  and never fails the backup itself.
#   ORAONE_BACKUP_LOCATION_LABEL   plain label recorded with the run
#                                  (default "host backup directory";
#                                  never a path or URL)
#
# Safety properties: one backup at a time per backup directory (flock), an
# existing output file is never overwritten, every required volume must
# exist and pass a gzip/tar integrity check, the encrypted bundle is
# decrypt-listed before it is moved into place, and retention only ever
# removes regular files with the exact generated name pattern for this
# mode — never the backup this run just wrote. Restore:
# scripts/restore-drill.sh proves a backup restores into a disposable
# database; the real restore procedure is in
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

ORAONE_HOME="${ORAONE_HOME:-/srv/apps/oraone/app}"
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
OUTPUT=""
WORK=""
TMP_OUTPUT=""
TMP_SIDECAR=""
ALERT_SENT=0
STATUS_SENT=0
DRY_PROBLEMS=0

log() { echo "[backup] $*"; }

alert() {
  # $1 = ok|failed. Best-effort; never fails the backup. Sent at most once
  # per run so the failure trap cannot double-ping after fail(). The URL
  # (which often embeds a token) goes to curl via a stdin config file, not
  # the argument list where any local user could read it from ps.
  local escaped_url
  if [ -n "${ORAONE_ALERT_WEBHOOK_URL:-}" ] && [ "$DRY_RUN" = "0" ] && [ "$ALERT_SENT" = "0" ]; then
    ALERT_SENT=1
    case "$ORAONE_ALERT_WEBHOOK_URL" in
      *$'\n'* | *$'\r'*)
        log "alert webhook URL contains a newline; not pinging it"
        return
        ;;
    esac
    escaped_url="${ORAONE_ALERT_WEBHOOK_URL//\\/\\\\}"
    escaped_url="${escaped_url//\"/\\\"}"
    printf 'url = "%s"\n' "$escaped_url" \
      | curl -fsS --max-time 10 -K - -H 'Content-Type: application/json' \
          -d "{\"event\":\"oraone_backup\",\"mode\":\"$MODE\",\"status\":\"$1\",\"timestamp\":\"$TIMESTAMP\"}" \
          >/dev/null 2>&1 || log "alert webhook ping failed (ignored)"
  fi
}

record_status() {
  # $1 = succeeded|failed. Best-effort, at most once per run, never in
  # dry-run, and never fails the backup: the console reports "never
  # recorded"/stale honestly when a record does not arrive. The token
  # goes to curl via a stdin config file, not its argument list.
  local escaped_url escaped_token label api_mode size_json occurred
  if [ "$DRY_RUN" != "0" ] || [ "$STATUS_SENT" != "0" ]; then
    return
  fi
  if [ -z "${ORAONE_BACKUP_STATUS_URL:-}" ] && [ -z "${ORAONE_BACKUP_STATUS_TOKEN:-}" ]; then
    return
  fi
  STATUS_SENT=1
  if [ -z "${ORAONE_BACKUP_STATUS_URL:-}" ] || [ -z "${ORAONE_BACKUP_STATUS_TOKEN:-}" ]; then
    log "backup status recording needs both ORAONE_BACKUP_STATUS_URL and ORAONE_BACKUP_STATUS_TOKEN; not recording"
    return
  fi
  case "$ORAONE_BACKUP_STATUS_URL" in
    *$'\n'* | *$'\r'*)
      log "backup status URL contains a newline; not recording"
      return
      ;;
  esac
  case "$ORAONE_BACKUP_STATUS_TOKEN" in
    *$'\n'* | *$'\r'*)
      log "backup status token contains a newline; not recording"
      return
      ;;
  esac
  label="${ORAONE_BACKUP_LOCATION_LABEL:-host backup directory}"
  if ! [[ "$label" =~ ^[A-Za-z0-9][A-Za-z0-9._\ -]{0,119}$ ]]; then
    log "ORAONE_BACKUP_LOCATION_LABEL is not a plain label; not recording"
    return
  fi
  if [ "$MODE" = "predeploy" ]; then api_mode="pre_deploy"; else api_mode="scheduled"; fi
  size_json="null"
  if [ -n "$OUTPUT" ] && [ -f "$OUTPUT" ]; then
    size_json="$(stat -c %s -- "$OUTPUT" 2>/dev/null || echo null)"
    case "$size_json" in *[!0-9]*) size_json="null" ;; esac
  fi
  occurred="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  escaped_url="${ORAONE_BACKUP_STATUS_URL//\\/\\\\}"
  escaped_url="${escaped_url//\"/\\\"}"
  escaped_token="${ORAONE_BACKUP_STATUS_TOKEN//\\/\\\\}"
  escaped_token="${escaped_token//\"/\\\"}"
  printf 'url = "%s"\nheader = "X-OraOne-Backup-Token: %s"\n' "$escaped_url" "$escaped_token" \
    | curl -fsS --max-time 10 -K - -H 'Content-Type: application/json' \
        -d "{\"kind\":\"backup\",\"status\":\"$1\",\"mode\":\"$api_mode\",\"occurred_at\":\"$occurred\",\"size_bytes\":$size_json,\"location_label\":\"$label\",\"idempotency_key\":\"backup-$MODE-$TIMESTAMP\"}" \
        >/dev/null 2>&1 || log "backup status recording failed (ignored; console will show stale/never recorded)"
}

fail() {
  log "ERROR: $*"
  alert failed
  record_status failed
  exit 1
}

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  if [ -n "$TMP_OUTPUT" ]; then
    rm -f -- "$TMP_OUTPUT" || true
  fi
  if [ -n "$TMP_SIDECAR" ]; then
    rm -f -- "$TMP_SIDECAR" || true
  fi
  if [ -n "$WORK" ] && [ "$WORK" != "/" ]; then
    rm -rf -- "$WORK" || true
  fi
  # Any non-zero exit that did not go through fail() (a raw command failing
  # under set -e, a signal) still alerts, so a dead-man's switch sees an
  # explicit failure instead of silence.
  if [ "$status" -ne 0 ]; then
    alert failed
    record_status failed
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

is_absolute() {
  case "$1" in
    /*) return 0 ;;
    *) return 1 ;;
  esac
}

has_newline() {
  case "$1" in
    *$'\n'* | *$'\r'*) return 0 ;;
    *) return 1 ;;
  esac
}

canonical_path() {
  # Resolve symlinks so "outside the live copy" checks cannot be bypassed
  # with a symlinked backup/passphrase path. GNU readlink -f also
  # canonicalises a not-yet-created final component.
  local resolved
  resolved="$(readlink -f -- "$1" 2>/dev/null || true)"
  if [ -n "$resolved" ]; then
    printf '%s\n' "$resolved"
  else
    printf '%s\n' "$1"
  fi
}

path_within() {
  # $1 = child, $2 = parent; true when child equals or sits under parent.
  case "$1" in
    "$2" | "$2"/*) return 0 ;;
    *) return 1 ;;
  esac
}

strip_trailing_slashes() {
  local path="$1"
  while [ "${#path}" -gt 1 ]; do
    case "$path" in
      */) path="${path%/}" ;;
      *) break ;;
    esac
  done
  printf '%s\n' "$path"
}

passphrase_problem() {
  # Echoes a short problem description, or nothing when the file is usable.
  local mode
  if [ ! -f "$PASSPHRASE_FILE" ]; then
    echo "missing"
    return
  fi
  if [ ! -s "$PASSPHRASE_FILE" ] || ! grep -q '[^[:space:]]' -- "$PASSPHRASE_FILE" 2>/dev/null; then
    echo "empty"
    return
  fi
  mode="$(stat -c %a -- "$PASSPHRASE_FILE" 2>/dev/null || true)"
  if [ -z "$mode" ]; then
    echo "cannot stat"
    return
  fi
  # stat %a is octal digits; any group/other bit exposes the passphrase.
  if [ $((8#$mode & 8#077)) -ne 0 ]; then
    echo "mode $mode grants group/other access (chmod 600 required)"
    return
  fi
  echo ""
}

# ── Configuration validation ─────────────────────────────────────────────────
# Retention count first: an unvalidated value is dangerous, not cosmetic.
# 0, a non-number (arithmetic treats it as 0) or a negative would make the
# old tail-based pruning delete every backup including the newest; "08"
# is invalid octal in arithmetic and "010" would silently mean 8.
if ! [[ "$KEEP" =~ ^[0-9]{1,5}$ ]]; then
  fail "retention count must be an integer between 1 and 10000 (got a non-numeric or oversized value)"
fi
KEEP=$((10#$KEEP))
if [ "$KEEP" -lt 1 ] || [ "$KEEP" -gt 10000 ]; then
  fail "retention count must be between 1 and 10000 (refusing to prune with keep=$KEEP)"
fi

[ -n "$BACKUP_DIR" ] || fail "ORAONE_BACKUP_DIR is required (absolute directory outside the live copy)"
[ -n "$PASSPHRASE_FILE" ] || fail "ORAONE_BACKUP_PASSPHRASE_FILE is required (chmod 600, outside the live copy)"
for path in "$BACKUP_DIR" "$PASSPHRASE_FILE" "$ORAONE_HOME"; do
  if has_newline "$path"; then
    fail "backup paths must not contain newline characters"
  fi
  if ! is_absolute "$path"; then
    fail "ORAONE_BACKUP_DIR, ORAONE_BACKUP_PASSPHRASE_FILE and ORAONE_HOME must be absolute paths (cron/systemd working directories are not predictable)"
  fi
done
BACKUP_DIR="$(canonical_path "$(strip_trailing_slashes "$BACKUP_DIR")")"
ORAONE_HOME="$(canonical_path "$(strip_trailing_slashes "$ORAONE_HOME")")"
PASSPHRASE_FILE="$(canonical_path "$PASSPHRASE_FILE")"
[ "$BACKUP_DIR" != "/" ] || fail "ORAONE_BACKUP_DIR must not be /"
[ "$ORAONE_HOME" != "/" ] || fail "ORAONE_HOME must not be /"
if path_within "$BACKUP_DIR" "$ORAONE_HOME" || path_within "$ORAONE_HOME" "$BACKUP_DIR"; then
  fail "ORAONE_BACKUP_DIR must be outside the live copy ($ORAONE_HOME) and must not contain it"
fi
if path_within "$PASSPHRASE_FILE" "$BACKUP_DIR" || path_within "$PASSPHRASE_FILE" "$ORAONE_HOME"; then
  fail "ORAONE_BACKUP_PASSPHRASE_FILE must be outside both the backup directory and the live copy"
fi
OUTPUT="${BACKUP_DIR}/${PREFIX}-${TIMESTAMP}.tar.gpg"

# ── Prerequisites ────────────────────────────────────────────────────────────
# Tool checks are hard failures on a real run; in dry-run they are reported
# in the plan (and make the dry-run exit non-zero) so the script can be
# validated on a machine without Docker without looking "ready".
for tool in docker gpg tar sha256sum flock stat readlink; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    if [ "$DRY_RUN" = "1" ]; then
      log "tool missing:    $tool (a real run would fail)"
      DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
    else
      fail "$tool is not on PATH"
    fi
  fi
done
if { [ -n "${ORAONE_ALERT_WEBHOOK_URL:-}" ] || [ -n "${ORAONE_BACKUP_STATUS_URL:-}" ]; } && ! command -v curl >/dev/null 2>&1; then
  log "tool missing:    curl (alert webhook / backup status recording is configured but cannot be sent)"
  if [ "$DRY_RUN" = "1" ]; then
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  fi
fi

if [ "$DRY_RUN" = "1" ]; then
  log "DRY RUN — nothing will be dumped, encrypted, uploaded or deleted."
  log "mode:            $MODE"
  log "would write:     $OUTPUT (mode 600) plus a .sha256 sidecar"
  log "would dump:      PostgreSQL database 'oraone' from container $POSTGRES_CONTAINER (pg_dump -Fc)"
  log "would archive:   volumes $UPLOADS_VOLUME, $CADDY_DATA_VOLUME, $CADDY_CONFIG_VOLUME (a missing volume fails the run)"
  log "would encrypt:   gpg --symmetric --cipher-algo AES256 with passphrase file $PASSPHRASE_FILE, then decrypt-list to verify"
  log "would keep:      newest $KEEP ${PREFIX}-<timestamp>.tar.gpg files in $BACKUP_DIR (never the file this run writes)"
  problem="$(passphrase_problem)"
  if [ -n "$problem" ]; then
    log "passphrase file: PROBLEM ($problem) at $PASSPHRASE_FILE (a real run would fail)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  else
    log "passphrase file: present, no group/other access"
  fi
  if [ -d "$BACKUP_DIR" ]; then
    dir_mode="$(stat -c %a -- "$BACKUP_DIR" 2>/dev/null || true)"
    dir_owner="$(stat -c %u -- "$BACKUP_DIR" 2>/dev/null || true)"
    if [ -n "$dir_mode" ] && [ $((8#$dir_mode & 8#077)) -ne 0 ] && [ "$dir_owner" != "$(id -u)" ]; then
      log "backup dir:      present but mode $dir_mode and not owned by this user (a real run would fail; chmod 700 it)"
      DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
    else
      log "backup dir:      present"
    fi
  elif [ -e "$BACKUP_DIR" ] || [ -L "$BACKUP_DIR" ]; then
    log "backup dir:      exists but is not a directory (a real run would fail)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  else
    log "backup dir:      missing (a real run would create it, mode 700)"
  fi
  if [ -e "$OUTPUT" ] || [ -L "$OUTPUT" ]; then
    log "output file:     already exists (a real run would refuse to overwrite it)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  fi
  if command -v docker >/dev/null 2>&1 \
    && [ "$(docker inspect -f '{{.State.Running}}' "$POSTGRES_CONTAINER" 2>/dev/null || true)" = "true" ]; then
    log "postgres:        container running"
  else
    log "postgres:        container NOT running (a real run would fail)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  fi
  if [ -n "${ORAONE_BACKUP_POST_COMMAND:-}" ]; then
    log "post-command:    configured (would run with the backup path as \$1, before retention)"
  else
    log "post-command:    not configured (no off-host copy)"
  fi
  if [ "$DRY_PROBLEMS" -gt 0 ]; then
    log "DRY RUN: $DRY_PROBLEMS prerequisite problem(s) above — a real run would fail."
    exit 1
  fi
  log "DRY RUN: prerequisites look ready."
  exit 0
fi

problem="$(passphrase_problem)"
[ -z "$problem" ] || fail "passphrase file $PASSPHRASE_FILE: $problem"
[ "$(docker inspect -f '{{.State.Running}}' "$POSTGRES_CONTAINER" 2>/dev/null || true)" = "true" ] \
  || fail "postgres container $POSTGRES_CONTAINER is not running; refusing to back up"

# ── Backup directory + single-run lock ───────────────────────────────────────
created_dir=0
if [ ! -d "$BACKUP_DIR" ]; then
  if [ -e "$BACKUP_DIR" ] || [ -L "$BACKUP_DIR" ]; then
    fail "ORAONE_BACKUP_DIR exists but is not a directory: $BACKUP_DIR"
  fi
  mkdir -p -- "$BACKUP_DIR" || fail "could not create backup directory $BACKUP_DIR"
  created_dir=1
  # Re-resolve now that it exists and re-check the nesting guards.
  BACKUP_DIR="$(canonical_path "$BACKUP_DIR")"
  if [ "$BACKUP_DIR" = "/" ] || path_within "$BACKUP_DIR" "$ORAONE_HOME" \
    || path_within "$ORAONE_HOME" "$BACKUP_DIR" || path_within "$PASSPHRASE_FILE" "$BACKUP_DIR"; then
    fail "resolved backup directory $BACKUP_DIR is not safely outside the live copy"
  fi
  OUTPUT="${BACKUP_DIR}/${PREFIX}-${TIMESTAMP}.tar.gpg"
fi
dir_mode="$(stat -c %a -- "$BACKUP_DIR")" || fail "could not stat backup directory $BACKUP_DIR"
if [ "$created_dir" = "1" ]; then
  chmod 700 "$BACKUP_DIR" || fail "could not set mode 700 on backup directory $BACKUP_DIR"
elif [ $((8#$dir_mode & 8#077)) -ne 0 ]; then
  # Tighten a dedicated directory we own; never chmod a shared/system
  # directory somebody pointed us at by mistake.
  if [ "$(stat -c %u -- "$BACKUP_DIR")" = "$(id -u)" ]; then
    chmod 700 "$BACKUP_DIR" || fail "could not set mode 700 on backup directory $BACKUP_DIR"
  else
    fail "backup directory $BACKUP_DIR has mode $dir_mode (group/other access) and is not owned by this user; chmod 700 it or point ORAONE_BACKUP_DIR at a dedicated directory"
  fi
fi

lock_file="$BACKUP_DIR/.backup.lock"
if [ -L "$lock_file" ] || { [ -e "$lock_file" ] && [ ! -f "$lock_file" ]; }; then
  fail "backup lock path $lock_file is not a regular file; refusing to follow it"
fi
exec 9>>"$lock_file"
if ! flock -n 9; then
  fail "another backup is already running for $BACKUP_DIR; refusing to run concurrently"
fi

if [ -e "$OUTPUT" ] || [ -L "$OUTPUT" ]; then
  fail "output file already exists, refusing to overwrite: $OUTPUT"
fi
if [ -e "${OUTPUT}.sha256" ] || [ -L "${OUTPUT}.sha256" ]; then
  fail "checksum sidecar already exists, refusing to overwrite: ${OUTPUT}.sha256"
fi

WORK="$(mktemp -d)"
chmod 700 "$WORK"

# ── Dump + archive ───────────────────────────────────────────────────────────
log "dumping PostgreSQL database 'oraone' from $POSTGRES_CONTAINER"
# PGPASSWORD is read from the postgres container's own environment; the value
# never reaches this script, the host shell history, or any log.
# Privileges are dumped on purpose (no --no-privileges): since the RLS
# cutover the app connects as oraone_app, and its grants must survive a
# restore or the restored app cannot read its own tables.
docker exec "$POSTGRES_CONTAINER" sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U oraone_admin -d oraone --format=custom --no-owner' \
  >"$WORK/database.dump" || fail "pg_dump failed"
[ -s "$WORK/database.dump" ] || fail "pg_dump produced an empty file"
[ "$(head -c 5 -- "$WORK/database.dump")" = "PGDMP" ] \
  || fail "pg_dump output is not a PostgreSQL custom-format dump (missing PGDMP header)"

for volume in "$UPLOADS_VOLUME" "$CADDY_DATA_VOLUME" "$CADDY_CONFIG_VOLUME"; do
  # A missing volume means an incomplete backup. Recording it as empty
  # would let a later restore wipe that volume, so fail instead.
  docker volume inspect "$volume" >/dev/null 2>&1 \
    || fail "required volume $volume does not exist; refusing to write an incomplete backup"
  log "archiving volume $volume"
  docker run --rm -v "${volume}:/data:ro" -v "$WORK:/backup" alpine:3.21 \
    tar -czf "/backup/${volume}.tar.gz" -C /data . \
    || fail "archiving volume $volume failed"
  [ -s "$WORK/${volume}.tar.gz" ] || fail "archiving volume $volume produced an empty file"
  tar -tzf "$WORK/${volume}.tar.gz" >/dev/null \
    || fail "gzip/tar integrity check failed for volume $volume archive"
done

# Manifest: what this backup is, without any secret values. Both values are
# allowlist-validated so a stray file/query result cannot inject extra
# manifest lines (or worse) into the bundle and drill logs.
image_tag="$(cat "$ORAONE_HOME/.image-tag" 2>/dev/null || true)"
if ! [[ "$image_tag" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]]; then
  image_tag="unknown"
fi
alembic_revision="$(docker exec "$POSTGRES_CONTAINER" sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" psql -U oraone_admin -d oraone -tA -c "SELECT version_num FROM alembic_version LIMIT 1"' \
  2>/dev/null || true)"
if ! [[ "$alembic_revision" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]]; then
  fail "could not read a valid Alembic revision from the database; refusing to write a backup with an unverifiable manifest"
fi
{
  echo "created_utc=$TIMESTAMP"
  echo "mode=$MODE"
  echo "image_tag=$image_tag"
  echo "alembic_revision=$alembic_revision"
} >"$WORK/manifest.txt"

# ── Encrypt, verify, publish ─────────────────────────────────────────────────
# Encrypt to an unpredictable temp name inside the backup directory (same
# filesystem, so the publish rename is atomic; a pre-planted symlink at a
# predictable .tmp path is never followed), decrypt-list the result to
# prove the passphrase round-trips and the bundle holds exactly the five
# expected files, then rename without clobbering.
TMP_OUTPUT="$(mktemp "$BACKUP_DIR/.${PREFIX}-${TIMESTAMP}.XXXXXX.tmp")"
chmod 600 "$TMP_OUTPUT"
log "encrypting bundle to $OUTPUT"
tar -cf - -C "$WORK" manifest.txt database.dump \
  "${UPLOADS_VOLUME}.tar.gz" "${CADDY_DATA_VOLUME}.tar.gz" "${CADDY_CONFIG_VOLUME}.tar.gz" \
  | gpg --batch --yes --symmetric --cipher-algo AES256 \
      --passphrase-file "$PASSPHRASE_FILE" --output "$TMP_OUTPUT" \
  || fail "encryption failed"
[ -s "$TMP_OUTPUT" ] || fail "encryption produced an empty file"
gpg --batch --yes --decrypt --passphrase-file "$PASSPHRASE_FILE" "$TMP_OUTPUT" \
  | tar -tf - >"$WORK/bundle-list.txt" \
  || fail "encrypted bundle failed decrypt/list verification; not publishing it"
printf '%s\n' manifest.txt database.dump \
  "${UPLOADS_VOLUME}.tar.gz" "${CADDY_DATA_VOLUME}.tar.gz" "${CADDY_CONFIG_VOLUME}.tar.gz" \
  | LC_ALL=C sort >"$WORK/bundle-expected.txt"
LC_ALL=C sort "$WORK/bundle-list.txt" >"$WORK/bundle-sorted.txt"
cmp -s "$WORK/bundle-expected.txt" "$WORK/bundle-sorted.txt" \
  || fail "encrypted bundle contents are not exactly the five expected files; not publishing it"
chmod 600 "$TMP_OUTPUT"
mv --no-clobber "$TMP_OUTPUT" "$OUTPUT" || fail "could not publish backup to $OUTPUT"
if [ -e "$TMP_OUTPUT" ]; then
  fail "output file appeared while publishing; refusing to overwrite: $OUTPUT"
fi
TMP_OUTPUT=""

hash_line="$(sha256sum -- "$OUTPUT")" || fail "backup written to $OUTPUT but checksum computation failed"
hash="${hash_line%% *}"
if ! [[ "$hash" =~ ^[0-9a-f]{64}$ ]]; then
  fail "backup written to $OUTPUT but checksum output was malformed"
fi
TMP_SIDECAR="$(mktemp "$BACKUP_DIR/.sha256.XXXXXX.tmp")"
printf '%s  %s\n' "$hash" "$(basename -- "$OUTPUT")" >"$TMP_SIDECAR"
chmod 600 "$TMP_SIDECAR"
mv --no-clobber "$TMP_SIDECAR" "${OUTPUT}.sha256" \
  || fail "backup written to $OUTPUT but checksum sidecar could not be published"
if [ -e "$TMP_SIDECAR" ]; then
  fail "checksum sidecar appeared while publishing; refusing to overwrite: ${OUTPUT}.sha256"
fi
TMP_SIDECAR=""
log "backup written: $OUTPUT ($(du -h -- "$OUTPUT" | cut -f1))"

# ── Optional off-host copy (before retention) ────────────────────────────────
# Pruning local backups before the off-host copy succeeds would reduce
# redundancy exactly when the copy path is broken, so retention is last.
if [ -n "${ORAONE_BACKUP_POST_COMMAND:-}" ]; then
  log "running ORAONE_BACKUP_POST_COMMAND"
  bash -c "$ORAONE_BACKUP_POST_COMMAND" _ "$OUTPUT" \
    || fail "post-command failed (backup itself is written; retention not run)"
  if [ ! -f "$OUTPUT" ]; then
    log "WARNING: post-command removed or moved $OUTPUT; retention will not count it"
  fi
fi

# ── Retention ────────────────────────────────────────────────────────────────
# Only regular files (never symlinks) with the exact generated name for
# this mode, directly inside the backup directory, newest timestamp first.
# Manually placed files, other modes' backups and the backup this run just
# wrote are never deleted, whatever the clock or file mtimes say.
shopt -s nullglob
all_matches=("$BACKUP_DIR/${PREFIX}"-*.tar.gpg)
shopt -u nullglob
candidates=()
for candidate in "${all_matches[@]}"; do
  candidate_base="$(basename -- "$candidate")"
  if [[ "$candidate_base" =~ ^${PREFIX}-[0-9]{8}T[0-9]{6}Z\.tar\.gpg$ ]] \
    && [ -f "$candidate" ] && [ ! -L "$candidate" ]; then
    candidates+=("$candidate")
  fi
done
sorted=()
if [ "${#candidates[@]}" -gt 0 ]; then
  mapfile -t sorted < <(printf '%s\n' "${candidates[@]}" | LC_ALL=C sort -r)
fi
kept=0
retention_failures=0
for old in "${sorted[@]}"; do
  kept=$((kept + 1))
  if [ "$kept" -le "$KEEP" ] || [ "$old" = "$OUTPUT" ]; then
    continue
  fi
  log "retention: removing $old"
  if ! rm -f -- "$old"; then
    retention_failures=$((retention_failures + 1))
    continue
  fi
  if [ -f "${old}.sha256" ] || [ -L "${old}.sha256" ]; then
    rm -f -- "${old}.sha256" || retention_failures=$((retention_failures + 1))
  fi
done
if [ "$retention_failures" -gt 0 ]; then
  fail "retention could not remove $retention_failures file(s) (backup itself is written)"
fi

alert ok
record_status succeeded
log "done"
