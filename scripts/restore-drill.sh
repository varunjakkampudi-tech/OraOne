#!/usr/bin/env bash
# Restore drill: prove an encrypted backup (scripts/backup.sh) actually
# restores, WITHOUT touching production. Decrypts into a temp directory,
# restores the database dump into a disposable PostgreSQL container (no
# published ports, no network, no production volumes), verifies schema
# markers and row counts, integrity-checks every volume archive, then
# removes everything it created, including the container's anonymous data
# volume.
#
# Usage:
#   scripts/restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]
#
#   --dry-run   check prerequisites (including the checksum sidecar when
#               present) and print the plan; decrypt/restore nothing.
#               Exits non-zero when a prerequisite is missing or unsafe.
#   --keep      keep the disposable container for inspection (default:
#               remove). It contains a restored copy of production data;
#               remove it manually as soon as inspection is done.
#
# Required environment:
#   ORAONE_BACKUP_PASSPHRASE_FILE  absolute path to the file holding the GPG
#                                  passphrase (chmod 600, no group/other
#                                  access)
# Optional:
#   ORAONE_BACKUP_STATUS_URL / ORAONE_BACKUP_STATUS_TOKEN
#                                  record the drill outcome for the Super
#                                  Admin console (see scripts/backup.sh).
#                                  Best-effort; never changes the drill
#                                  result. Token goes via curl stdin
#                                  config, never the argument list.
#
# Guard rails: the drill target is hard-coded to a randomly named
# disposable container and the oraone_drill database; it refuses to reuse
# or remove a container it did not create, and cleanup only removes a
# container carrying this drill's label. The bundle must contain exactly
# the five regular files scripts/backup.sh writes — symlinks, hardlinks,
# extra entries and a manifest that could smuggle log content are refused
# before anything is extracted or printed. This script never connects to
# the production database and never writes to a production volume. The
# real restore procedure is in docs/operations/BACKUP-RESTORE.md. Secret
# values are never printed.

set -euo pipefail
umask 077

BACKUP_FILE=""
DRY_RUN=0
KEEP=0
END_OF_OPTIONS=0
for arg in "$@"; do
  if [ "$END_OF_OPTIONS" = "1" ]; then
    if [ -n "$BACKUP_FILE" ]; then
      echo "usage: restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]" >&2
      exit 2
    fi
    BACKUP_FILE="$arg"
    continue
  fi
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --keep) KEEP=1 ;;
    --) END_OF_OPTIONS=1 ;;
    -*)
      echo "usage: restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]" >&2
      exit 2
      ;;
    *)
      if [ -n "$BACKUP_FILE" ]; then
        echo "usage: restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]" >&2
        exit 2
      fi
      BACKUP_FILE="$arg"
      ;;
  esac
done

PASSPHRASE_FILE="${ORAONE_BACKUP_PASSPHRASE_FILE:-}"
DRILL_IMAGE="pgvector/pgvector:pg16"
DRILL_DB="oraone_drill"
PROD_CONTAINER="oraone-prod-postgres"
CHECK_TABLES="users agents conversations organizations"
EXPECTED_ENTRIES="manifest.txt database.dump oraone_uploads.tar.gz oraone_caddy_data.tar.gz oraone_caddy_config.tar.gz"
WORK=""
CONTAINER_CREATED=0
DRY_PROBLEMS=0
MANIFEST_REVISION=""
STATUS_SENT=0

log() { echo "[restore-drill] $*"; }
fail() {
  log "ERROR: $*"
  exit 1
}

# Random suffix: a predictable name could be pre-created by someone else,
# and cleanup must never remove a container this run did not create.
drill_suffix="$(head -c 6 /dev/urandom | od -An -tx1 | tr -d ' \n')"
if ! [[ "$drill_suffix" =~ ^[0-9a-f]{12}$ ]]; then
  fail "could not generate a random drill container suffix"
fi
DRILL_CONTAINER="oraone-restore-drill-$$-$drill_suffix"
if [ "$DRILL_CONTAINER" = "$PROD_CONTAINER" ] || [ "$DRILL_DB" = "oraone" ]; then
  fail "drill target collides with production; refusing to run"
fi

record_status() {
  # $1 = succeeded|failed. Best-effort, at most once, never in dry-run,
  # never changes the drill result: the console reports the drill as
  # never recorded/stale honestly when a record does not arrive.
  local escaped_url escaped_token size_json occurred revision_json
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
  size_json="null"
  if [ -n "$BACKUP_FILE" ] && [ -f "$BACKUP_FILE" ]; then
    size_json="$(stat -c %s -- "$BACKUP_FILE" 2>/dev/null || echo null)"
    case "$size_json" in *[!0-9]*) size_json="null" ;; esac
  fi
  revision_json="null"
  if [[ "$MANIFEST_REVISION" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]]; then
    revision_json="\"$MANIFEST_REVISION\""
  fi
  occurred="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  escaped_url="${ORAONE_BACKUP_STATUS_URL//\\/\\\\}"
  escaped_url="${escaped_url//\"/\\\"}"
  escaped_token="${ORAONE_BACKUP_STATUS_TOKEN//\\/\\\\}"
  escaped_token="${escaped_token//\"/\\\"}"
  printf 'url = "%s"\nheader = "X-OraOne-Backup-Token: %s"\n' "$escaped_url" "$escaped_token" \
    | curl -fsS --max-time 10 -K - -H 'Content-Type: application/json' \
        -d "{\"kind\":\"restore_drill\",\"status\":\"$1\",\"mode\":\"restore_drill\",\"occurred_at\":\"$occurred\",\"size_bytes\":$size_json,\"alembic_revision\":$revision_json,\"idempotency_key\":\"restore-drill-$drill_suffix\"}" \
        >/dev/null 2>&1 || log "backup status recording failed (ignored; console will show drill stale/never recorded)"
}

cleanup() {
  local status=$?
  local cleanup_failed=0
  local label
  trap - EXIT INT TERM
  if [ "$CONTAINER_CREATED" = "1" ]; then
    if [ "$KEEP" = "1" ]; then
      log "WARNING: keeping disposable container $DRILL_CONTAINER — it holds a restored copy of production data. Remove it with: docker rm -f -v $DRILL_CONTAINER"
    else
      label="$(docker inspect -f '{{index .Config.Labels "oraone.restore-drill"}}' "$DRILL_CONTAINER" 2>/dev/null || true)"
      if [ "$label" != "1" ]; then
        log "ERROR: refusing to remove container $DRILL_CONTAINER without this drill's label; check it manually (it may hold restored production data)"
        cleanup_failed=1
      elif ! docker rm -f -v "$DRILL_CONTAINER" >/dev/null 2>&1; then
        # -v also removes the anonymous PostgreSQL data volume; without it
        # the restored production database would stay on the host.
        log "ERROR: could not remove disposable container $DRILL_CONTAINER and its data volume; remove it manually: docker rm -f -v $DRILL_CONTAINER"
        cleanup_failed=1
      fi
    fi
  fi
  if [ -n "$WORK" ] && [ "$WORK" != "/" ]; then
    if ! rm -rf -- "$WORK"; then
      log "ERROR: could not remove temp directory $WORK (it holds decrypted backup contents)"
      cleanup_failed=1
    fi
  fi
  if [ "$cleanup_failed" = "1" ] && [ "$status" -eq 0 ]; then
    status=1
  fi
  if [ "$status" -eq 0 ]; then
    record_status succeeded
  else
    record_status failed
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

passphrase_problem() {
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
  if [ $((8#$mode & 8#077)) -ne 0 ]; then
    echo "mode $mode grants group/other access (chmod 600 required)"
    return
  fi
  echo ""
}

verify_checksum() {
  # The sidecar is verified by parsing it, never by handing it to
  # sha256sum -c: a replaced sidecar could otherwise name a different
  # file (which then "verifies" while the backup itself is corrupt) or
  # point outside the backup directory. Exactly one entry, naming exactly
  # this backup file, with a matching hash.
  local sidecar="${BACKUP_FILE}.sha256"
  local size line expected separator entry_name actual_line actual
  local -a lines
  if [ ! -e "$sidecar" ] && [ ! -L "$sidecar" ]; then
    log "WARNING: checksum sidecar absent; relying on GPG decryption and restore verification only"
    return 0
  fi
  if [ ! -f "$sidecar" ] || [ -L "$sidecar" ]; then
    log "ERROR: checksum sidecar is not a regular file: $sidecar"
    return 1
  fi
  size="$(stat -c %s -- "$sidecar" 2>/dev/null || true)"
  if [ -z "$size" ] || [ "$size" -gt 4096 ]; then
    log "ERROR: checksum sidecar has an implausible size: $sidecar"
    return 1
  fi
  mapfile -t lines <"$sidecar"
  if [ "${#lines[@]}" -ne 1 ]; then
    log "ERROR: checksum sidecar must contain exactly one entry: $sidecar"
    return 1
  fi
  line="${lines[0]%$'\r'}"
  expected="${line:0:64}"
  separator="${line:64:2}"
  entry_name="${line:66}"
  if ! [[ "$expected" =~ ^[0-9a-fA-F]{64}$ ]]; then
    log "ERROR: checksum sidecar does not start with a SHA-256 hash: $sidecar"
    return 1
  fi
  if [ "$separator" != "  " ] && [ "$separator" != " *" ]; then
    log "ERROR: checksum sidecar is malformed: $sidecar"
    return 1
  fi
  if [ "$entry_name" != "$(basename -- "$BACKUP_FILE")" ]; then
    log "ERROR: checksum sidecar names a different file than the backup; refusing to trust it"
    return 1
  fi
  actual_line="$(sha256sum -- "$BACKUP_FILE")" || return 1
  actual="${actual_line%% *}"
  expected="$(printf '%s' "$expected" | tr 'A-F' 'a-f')"
  if [ "$actual" != "$expected" ]; then
    log "ERROR: checksum mismatch — this backup copy is corrupt"
    return 1
  fi
  log "checksum sidecar: verified"
  return 0
}

[ -n "$BACKUP_FILE" ] || { echo "usage: restore-drill.sh <backup.tar.gpg> [--dry-run] [--keep]" >&2; exit 2; }
case "$BACKUP_FILE" in
  *$'\n'* | *$'\r'*) fail "backup file path must not contain newline characters" ;;
esac
[ -f "$BACKUP_FILE" ] || fail "backup file not found: $BACKUP_FILE"
[ -n "$PASSPHRASE_FILE" ] || fail "ORAONE_BACKUP_PASSPHRASE_FILE is required"
case "$PASSPHRASE_FILE" in
  /*) ;;
  *) fail "ORAONE_BACKUP_PASSPHRASE_FILE must be an absolute path" ;;
esac
case "$PASSPHRASE_FILE" in
  *$'\n'* | *$'\r'*) fail "passphrase file path must not contain newline characters" ;;
esac
if command -v readlink >/dev/null 2>&1; then
  resolved_passphrase="$(readlink -f -- "$PASSPHRASE_FILE" 2>/dev/null || true)"
  if [ -n "$resolved_passphrase" ]; then
    PASSPHRASE_FILE="$resolved_passphrase"
  fi
fi

for tool in docker gpg tar sha256sum stat; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    if [ "$DRY_RUN" = "1" ]; then
      log "tool missing:    $tool (a real run would fail)"
      DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
    else
      fail "$tool is not on PATH"
    fi
  fi
done

if [ "$DRY_RUN" = "1" ]; then
  log "DRY RUN — nothing will be decrypted, restored or removed."
  log "backup file:     $BACKUP_FILE ($(du -h -- "$BACKUP_FILE" | cut -f1))"
  if [ ! -s "$BACKUP_FILE" ]; then
    log "backup file:     PROBLEM (empty; a real run would fail)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  fi
  if ! verify_checksum; then
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  fi
  problem="$(passphrase_problem)"
  if [ -n "$problem" ]; then
    log "passphrase file: PROBLEM ($problem) at $PASSPHRASE_FILE (a real run would fail)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  else
    log "passphrase file: present, no group/other access"
  fi
  if command -v docker >/dev/null 2>&1 && ! docker info >/dev/null 2>&1; then
    log "docker:          daemon not reachable (a real run would fail)"
    DRY_PROBLEMS=$((DRY_PROBLEMS + 1))
  fi
  log "would start:     disposable container $DRILL_CONTAINER from $DRILL_IMAGE (no network, no published ports, no production volumes)"
  log "would restore:   database.dump into database '$DRILL_DB' with pg_restore --exit-on-error"
  log "would verify:    alembic_version revision (matching the manifest), pgvector extension, row counts for: $CHECK_TABLES"
  log "would verify:    gzip/tar integrity and file counts for oraone_uploads.tar.gz, oraone_caddy_data.tar.gz, oraone_caddy_config.tar.gz (listed only, nothing extracted to production)"
  if [ "$KEEP" = "1" ]; then
    log "would keep:      the disposable container afterwards (--keep; it would hold restored production data)"
  else
    log "would remove:    the disposable container, its anonymous data volume and temp files afterwards"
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
[ -s "$BACKUP_FILE" ] || fail "backup file is empty: $BACKUP_FILE"
docker info >/dev/null 2>&1 || fail "docker daemon is not reachable"
if docker container inspect "$DRILL_CONTAINER" >/dev/null 2>&1; then
  fail "container $DRILL_CONTAINER already exists; refusing to reuse or remove a container this drill did not create"
fi
verify_checksum || exit 1

WORK="$(mktemp -d)"
chmod 700 "$WORK"

# ── Decrypt and validate the bundle before extracting anything ───────────────
log "decrypting backup into a temp directory"
gpg --batch --yes --decrypt --passphrase-file "$PASSPHRASE_FILE" \
  --output "$WORK/bundle.tar" "$BACKUP_FILE" \
  || fail "decryption failed (wrong passphrase or corrupt backup)"
[ -s "$WORK/bundle.tar" ] || fail "decrypted bundle is empty"
tar -tvf "$WORK/bundle.tar" >"$WORK/bundle-listing.txt" \
  || fail "decrypted bundle is not a readable tar archive"
entry_count=0
seen_entries=" "
while IFS= read -r entry_line; do
  entry_count=$((entry_count + 1))
  mode_field="${entry_line%% *}"
  # Only plain regular files: a symlink/hardlink/device entry (for example
  # manifest.txt -> the passphrase file, which the old script then printed
  # to the log) or a setuid file is refused before extraction.
  if [ "${mode_field:0:1}" != "-" ]; then
    fail "backup bundle contains a non-regular-file entry; refusing to extract it"
  fi
  case "$mode_field" in
    *[sStT]*) fail "backup bundle contains a setuid/setgid/sticky entry; refusing to extract it" ;;
  esac
  read -r -a entry_fields <<<"$entry_line"
  if [ "${#entry_fields[@]}" -ne 6 ]; then
    fail "backup bundle contains an entry with an unexpected name; refusing to extract it"
  fi
  entry_name="${entry_fields[5]}"
  case " $EXPECTED_ENTRIES " in
    *" $entry_name "*) ;;
    *) fail "backup bundle contains unexpected entry '$entry_name'; refusing to extract it" ;;
  esac
  case "$seen_entries" in
    *" $entry_name "*) fail "backup bundle contains duplicate entry '$entry_name'; refusing to extract it" ;;
  esac
  seen_entries="$seen_entries$entry_name "
done <"$WORK/bundle-listing.txt"
[ "$entry_count" -eq 5 ] \
  || fail "backup bundle must contain exactly the five files scripts/backup.sh writes (found $entry_count)"
tar --no-same-owner --no-same-permissions -xf "$WORK/bundle.tar" -C "$WORK" \
  || fail "bundle extraction failed"
rm -f -- "$WORK/bundle.tar" "$WORK/bundle-listing.txt"
for entry_name in $EXPECTED_ENTRIES; do
  if [ ! -f "$WORK/$entry_name" ] || [ -L "$WORK/$entry_name" ]; then
    fail "extracted bundle entry is not a regular file: $entry_name"
  fi
done
[ -s "$WORK/database.dump" ] || fail "backup bundle database.dump is empty"
[ "$(head -c 5 -- "$WORK/database.dump")" = "PGDMP" ] \
  || fail "backup bundle database.dump is not a PostgreSQL custom-format dump (missing PGDMP header)"

# Manifest: print only allowlisted keys with allowlisted values, so bundle
# content can never smuggle arbitrary text (or a secret) into the log.
manifest_size="$(stat -c %s -- "$WORK/manifest.txt")"
[ "$manifest_size" -le 4096 ] || fail "backup bundle manifest.txt is implausibly large"
log "manifest:"
while IFS= read -r manifest_line || [ -n "$manifest_line" ]; do
  manifest_key="${manifest_line%%=*}"
  manifest_value="${manifest_line#*=}"
  if [ "$manifest_key" = "$manifest_line" ]; then
    fail "backup bundle manifest.txt contains a malformed line"
  fi
  case "$manifest_key" in
    created_utc)
      [[ "$manifest_value" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || fail "manifest created_utc is malformed"
      ;;
    mode)
      [ "$manifest_value" = "scheduled" ] || [ "$manifest_value" = "predeploy" ] \
        || fail "manifest mode is malformed"
      ;;
    image_tag)
      [[ "$manifest_value" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] || fail "manifest image_tag is malformed"
      ;;
    alembic_revision)
      [[ "$manifest_value" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] || fail "manifest alembic_revision is malformed"
      [ -z "$MANIFEST_REVISION" ] || fail "manifest alembic_revision appears twice"
      MANIFEST_REVISION="$manifest_value"
      ;;
    *)
      log "  (ignoring unknown manifest key)"
      continue
      ;;
  esac
  log "  $manifest_key=$manifest_value"
done <"$WORK/manifest.txt"
[ -n "$MANIFEST_REVISION" ] || fail "backup bundle manifest.txt has no alembic_revision"

# Every volume archive must at least be a readable gzip/tar; a corrupt
# archive must fail the drill, not be masked while counting files.
for archive in oraone_uploads.tar.gz oraone_caddy_data.tar.gz oraone_caddy_config.tar.gz; do
  tar --quoting-style=escape -tzf "$WORK/$archive" >"$WORK/archive-listing.txt" \
    || fail "gzip/tar integrity check failed for $archive in the backup bundle"
  archive_count="$(grep -vc '/$' "$WORK/archive-listing.txt" || true)"
  log "$archive: $archive_count files (listed only, not extracted)"
  if [ "$archive" != "oraone_uploads.tar.gz" ] && [ "$archive_count" = "0" ]; then
    log "WARNING: $archive is empty; Caddy state would not be restored from this backup"
  fi
done
rm -f -- "$WORK/archive-listing.txt"

# ── Disposable database ──────────────────────────────────────────────────────
log "starting disposable PostgreSQL container $DRILL_CONTAINER"
# Throwaway password for the disposable instance only, passed via a
# mode-600 env file so it does not appear in the docker run argument list;
# the container has no network and publishes no ports.
drill_password="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
if ! [[ "$drill_password" =~ ^[0-9a-f]{64}$ ]]; then
  fail "could not generate a throwaway drill password"
fi
{
  echo "POSTGRES_USER=oraone_admin"
  echo "POSTGRES_PASSWORD=$drill_password"
  echo "POSTGRES_DB=$DRILL_DB"
} >"$WORK/drill.env"
chmod 600 "$WORK/drill.env"
if ! docker run -d --name "$DRILL_CONTAINER" --label oraone.restore-drill=1 \
  --network none --env-file "$WORK/drill.env" "$DRILL_IMAGE" >/dev/null; then
  # The name was verified free above, so a labelled container with this
  # name can only be the one this run just created; adopt it for cleanup.
  if [ "$(docker inspect -f '{{index .Config.Labels "oraone.restore-drill"}}' "$DRILL_CONTAINER" 2>/dev/null || true)" = "1" ]; then
    CONTAINER_CREATED=1
  fi
  fail "could not start disposable PostgreSQL container $DRILL_CONTAINER"
fi
CONTAINER_CREATED=1

ready=0
for _ in $(seq 1 30); do
  if [ "$(docker inspect -f '{{.State.Running}}' "$DRILL_CONTAINER" 2>/dev/null || true)" != "true" ]; then
    fail "disposable PostgreSQL container exited during startup (re-run with --keep to inspect it)"
  fi
  if docker exec "$DRILL_CONTAINER" pg_isready -U oraone_admin -d "$DRILL_DB" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
[ "$ready" = "1" ] || fail "disposable PostgreSQL did not become ready"

psql_drill() {
  # SQL arrives on stdin, never interpolated into a shell string.
  printf '%s\n' "$1" | docker exec -i "$DRILL_CONTAINER" sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" psql -v ON_ERROR_STOP=1 -U oraone_admin -d oraone_drill -tA'
}

# Final guard before any restore: prove the target really is the drill
# database in the disposable container, not production.
target_db="$(psql_drill "SELECT current_database()" 2>/dev/null || true)"
[ "$target_db" = "$DRILL_DB" ] \
  || fail "restore target is not the disposable $DRILL_DB database; refusing to restore"

# The dump carries oraone_app grant ACLs (RLS cutover: the app role's
# privileges must survive a restore), so the role must exist first.
psql_drill "DO \$\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'oraone_app') THEN CREATE ROLE oraone_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; END IF; END \$\$;" >/dev/null \
  || fail "could not pre-create oraone_app role in drill container"

log "restoring dump into $DRILL_DB"
docker cp "$WORK/database.dump" "$DRILL_CONTAINER:/tmp/database.dump" \
  || fail "could not copy dump into the disposable container"
docker exec "$DRILL_CONTAINER" sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore --exit-on-error -U oraone_admin -d oraone_drill --no-owner /tmp/database.dump' \
  || fail "pg_restore failed"

revision="$(psql_drill "SELECT version_num FROM alembic_version LIMIT 1" 2>/dev/null || true)"
if ! [[ "$revision" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]]; then
  fail "restored database has no valid alembic_version revision"
fi
[ "$revision" = "$MANIFEST_REVISION" ] \
  || fail "restored alembic revision $revision does not match the backup manifest ($MANIFEST_REVISION)"
log "alembic revision: $revision (matches manifest)"

vector="$(psql_drill "SELECT count(*) FROM pg_extension WHERE extname='vector'" 2>/dev/null || true)"
[ "$vector" = "1" ] || fail "pgvector extension missing in restored database"
log "pgvector extension: present"

for table in $CHECK_TABLES; do
  count="$(psql_drill "SELECT count(*) FROM \"$table\"" 2>/dev/null || true)"
  if ! [[ "$count" =~ ^[0-9]+$ ]]; then
    fail "table $table missing or unreadable in restored database"
  fi
  log "table $table: $count rows"
done

log "DRILL PASSED — backup restores and schema markers verify."
log "Record the date, backup file and alembic revision in docs/operations/BACKUP-RESTORE.md drill evidence."
