#!/usr/bin/env bash
# Production host side of .github/workflows/deploy.yml. Runs over ssh with
# the script on stdin:
#   ssh <host> "bash -s -- deploy <commit-sha> <archive-sha256>" < scripts/deploy-remote.sh
#   ssh <host> "bash -s -- rollback"            < scripts/deploy-remote.sh
#
# Layout on the host (base overridable with ORAONE_DEPLOY_BASE):
#   /srv/apps/oraone/app          live copy (docker compose runs from here)
#   /srv/apps/oraone/app-new      staged copy, extracted from the uploaded archive
#   /srv/apps/oraone/app-prev     previous live copy, kept for rollback
#   /srv/apps/oraone/app-failed   a copy that was rolled back, kept for inspection
#   /srv/apps/oraone/docker-compose.override.yml
#                                 host override (published ports, proxy profile);
#                                 included in every Compose call when present
#
# ENV-FILE CONTRACT (one name everywhere — never `.env` in production):
#   <copy>/.env.production          Compose interpolation values (--env-file)
#   <copy>/backend/.env.production  application settings (env_file)
# Both are copied from the live copy into the staged copy (chmod 600). Their
# contents are never printed; nothing here echoes environment values.
#
# IMAGE TAGS: the commit SHA passed to `deploy` becomes IMAGE_TAG for Compose
# (oraone-backend:<sha>, oraone-frontend:<sha>) and is recorded in
# <copy>/.image-tag. Rollback re-reads the previous copy's .image-tag, so it
# restarts the previous release's exact images. Old SHA images are kept on
# the host for this; only dangling images are pruned after a good deploy.
#
# PRE-DEPLOY BACKUP: before the swap (and therefore before any migration),
# scripts/backup.sh --pre-deploy takes an encrypted database + uploads +
# Caddy backup of the running stack. If the stack is running and the backup
# is not configured or fails, the deploy ABORTS before touching the live
# copy. The only override is ORAONE_SKIP_PREDEPLOY_BACKUP=1 in the live
# .env.production, which must be a deliberate, temporary operator decision
# (see docs/operations/DEPLOYMENT.md "Migration rollback plan").
#
# ROLLBACK SCOPE: rollback restarts the previous code/images. It does NOT
# downgrade the database schema automatically — migrations are forward-only
# in the deploy path. If the new release migrated the schema incompatibly,
# follow the migration rollback plan in docs/operations/DEPLOYMENT.md
# (restore the pre-deploy backup) instead of relying on code rollback alone.

set -euo pipefail

MODE="${1:-}"
IMAGE_TAG_ARG="${2:-}"
ARCHIVE_SHA256_ARG="${3:-}"
BASE="${ORAONE_DEPLOY_BASE:-/srv/apps/oraone}"
LIVE="$BASE/app"
NEW="$BASE/app-new"
PREV="$BASE/app-prev"
FAILED="$BASE/app-failed"
OVERRIDE="$BASE/docker-compose.override.yml"
ARCHIVE=/tmp/oraone-release.tar.gz
SWAPPED=0

log() {
  echo "[deploy-remote] $*"
}

# Read one KEY=value from an env file without sourcing it (values may contain
# characters a shell would interpret) and without printing anything else.
# Prints the value (surrounding quotes stripped) or nothing.
read_env_key() {
  local file="$1" key="$2" line value
  line="$(grep -m1 -E "^${key}=" "$file" 2>/dev/null || true)"
  value="${line#*=}"
  value="${value%\"}"
  value="${value#\"}"
  value="${value%\'}"
  value="${value#\'}"
  printf '%s' "$value"
}

alert() {
  # $1 = deploy_ok|deploy_failed|rollback_ok. Best-effort; never fails deploy.
  local url
  url="$(read_env_key "$LIVE/.env.production" ORAONE_ALERT_WEBHOOK_URL)"
  if [ -n "$url" ]; then
    curl -fsS --max-time 10 -H 'Content-Type: application/json' \
      -d "{\"event\":\"oraone_deploy\",\"status\":\"$1\",\"image_tag\":\"$(cat "$LIVE/.image-tag" 2>/dev/null || echo unknown)\"}" \
      "$url" >/dev/null 2>&1 || log "alert webhook ping failed (ignored)"
  fi
}

compose_up() {
  # $1 = copy directory, $2 = "build" (default) or "no-build"
  local dir="$1" build="${2:-build}" tag
  tag="$(cat "$dir/.image-tag" 2>/dev/null || true)"
  if [ -z "$tag" ]; then
    log "no .image-tag in $dir; refusing to start with an untagged image"
    return 1
  fi
  log "starting stack in $dir with IMAGE_TAG=$tag"
  local override_args=()
  if [ -f "$OVERRIDE" ]; then
    override_args=(-f "$OVERRIDE")
  fi
  if [ "$build" = "no-build" ]; then
    (cd "$dir" && IMAGE_TAG="$tag" docker compose --env-file .env.production -f docker-compose.prod.yml "${override_args[@]}" up -d)
  else
    (cd "$dir" && IMAGE_TAG="$tag" docker compose --env-file .env.production -f docker-compose.prod.yml "${override_args[@]}" up -d --build)
  fi
  # The proxy bind-mounts ./Caddyfile and keeps its loaded config in memory.
  # Compose cannot see a Caddyfile content change (the mount path is the
  # same string in every copy), so a plain `up -d` leaves the old edge
  # config running — compression and security headers included. Recreate
  # the proxy when it is part of the running stack so it re-reads the file
  # from the copy just swapped in. Brief edge restart; certificates persist
  # on the oraone_caddy_data volume.
  if [ "$(docker inspect -f '{{.State.Running}}' oraone-prod-proxy 2>/dev/null || true)" = "true" ]; then
    log "recreating proxy so it re-reads the Caddyfile from $dir"
    (cd "$dir" && IMAGE_TAG="$tag" docker compose --env-file .env.production -f docker-compose.prod.yml "${override_args[@]}" up -d --no-deps --force-recreate proxy)
  fi
}

predeploy_backup() {
  # Runs the NEW copy's backup script against the still-live stack.
  local pg_running
  pg_running="$(docker inspect -f '{{.State.Running}}' oraone-prod-postgres 2>/dev/null || true)"
  if [ "$pg_running" != "true" ]; then
    log "postgres is not running (first deploy?); skipping pre-deploy backup"
    return 0
  fi
  if [ "$(read_env_key "$LIVE/.env.production" ORAONE_SKIP_PREDEPLOY_BACKUP)" = "1" ]; then
    log "WARNING: ORAONE_SKIP_PREDEPLOY_BACKUP=1 — deploying WITHOUT a pre-deploy backup."
    log "WARNING: a schema migration in this release then has no restore point."
    return 0
  fi
  local backup_dir passphrase_file post_command alert_url
  backup_dir="$(read_env_key "$LIVE/.env.production" ORAONE_BACKUP_DIR)"
  passphrase_file="$(read_env_key "$LIVE/.env.production" ORAONE_BACKUP_PASSPHRASE_FILE)"
  post_command="$(read_env_key "$LIVE/.env.production" ORAONE_BACKUP_POST_COMMAND)"
  alert_url="$(read_env_key "$LIVE/.env.production" ORAONE_ALERT_WEBHOOK_URL)"
  if [ -z "$backup_dir" ] || [ -z "$passphrase_file" ]; then
    log "pre-deploy backup is not configured (ORAONE_BACKUP_DIR / ORAONE_BACKUP_PASSPHRASE_FILE"
    log "missing in $LIVE/.env.production). Aborting before the swap; the live copy is untouched."
    log "Configure backups (docs/operations/BACKUP-RESTORE.md) or, as a deliberate temporary"
    log "decision, set ORAONE_SKIP_PREDEPLOY_BACKUP=1 in $LIVE/.env.production."
    return 1
  fi
  log "taking pre-deploy backup (database + uploads + Caddy volumes)"
  ORAONE_HOME="$LIVE" \
    ORAONE_BACKUP_DIR="$backup_dir" \
    ORAONE_BACKUP_PASSPHRASE_FILE="$passphrase_file" \
    ORAONE_BACKUP_POST_COMMAND="$post_command" \
    ORAONE_ALERT_WEBHOOK_URL="$alert_url" \
    bash "$NEW/scripts/backup.sh" --pre-deploy
}

rollback() {
  if [ ! -d "$PREV" ]; then
    log "no previous copy at $PREV; nothing to roll back to"
    return 1
  fi
  log "rolling back to the previous copy (code/images only; schema is NOT downgraded)"
  rm -rf "$FAILED"
  if [ -d "$LIVE" ]; then
    mv "$LIVE" "$FAILED"
  fi
  mv "$PREV" "$LIVE"
  # Previous SHA images should still be on the host; rebuild only if missing.
  compose_up "$LIVE" no-build || compose_up "$LIVE" build
  alert rollback_ok
  log "rollback complete"
}

on_error() {
  local status=$?
  log "deploy step failed (exit $status)"
  if [ "$SWAPPED" = "1" ]; then
    rollback || log "rollback also failed; inspect $LIVE and $FAILED on the host"
  fi
  alert deploy_failed
  exit "$status"
}

deploy() {
  if [ -z "$IMAGE_TAG_ARG" ]; then
    log "deploy requires the commit SHA: deploy-remote.sh deploy <commit-sha> <archive-sha256>"
    exit 2
  fi
  case "$IMAGE_TAG_ARG" in
    *[!0-9a-f]*)
      log "commit SHA must be lowercase hex; refusing IMAGE_TAG=$IMAGE_TAG_ARG"
      exit 2
      ;;
  esac
  if [ "${#IMAGE_TAG_ARG}" -lt 7 ] || [ "${#IMAGE_TAG_ARG}" -gt 64 ]; then
    log "commit SHA length looks wrong; refusing IMAGE_TAG=$IMAGE_TAG_ARG"
    exit 2
  fi
  if [ ! -f "$ARCHIVE" ]; then
    log "release archive $ARCHIVE is missing"
    exit 1
  fi
  # Fail closed: the uploaded archive must be exactly the one the workflow
  # built from the CI-verified commit. No checksum, no deploy.
  case "$ARCHIVE_SHA256_ARG" in
    *[!0-9a-f]*|"")
      log "deploy requires the archive SHA-256 (64 lowercase hex); refusing"
      exit 2
      ;;
  esac
  if [ "${#ARCHIVE_SHA256_ARG}" -ne 64 ]; then
    log "archive SHA-256 length looks wrong; refusing"
    exit 2
  fi
  actual_sha256="$(sha256sum "$ARCHIVE" | cut -d' ' -f1)"
  if [ "$actual_sha256" != "$ARCHIVE_SHA256_ARG" ]; then
    log "release archive checksum mismatch; refusing to extract"
    exit 1
  fi
  log "release archive checksum verified for $IMAGE_TAG_ARG"
  if [ ! -f "$LIVE/.env.production" ] || [ ! -f "$LIVE/backend/.env.production" ]; then
    log "live env files are missing ($LIVE/.env.production and/or $LIVE/backend/.env.production);"
    log "refusing to deploy without them (see docs/operations/DEPLOYMENT.md step 1)"
    exit 1
  fi

  # The app connects as the non-owner oraone_app role (RLS enforcing). The
  # Compose file carries a non-credential sentinel default so CI can render
  # the config; a real deploy must have the actual password set, otherwise
  # the backend would fail database auth after the swap. Refuse up front.
  app_db_password="$(read_env_key "$LIVE/.env.production" APP_DB_PASSWORD)"
  if [ -z "$app_db_password" ] || [ "$app_db_password" = "app-db-password-not-set" ]; then
    log "APP_DB_PASSWORD is not set in $LIVE/.env.production;"
    log "refusing to deploy (the oraone_app role password is required for RLS)"
    exit 1
  fi
  unset app_db_password

  rm -rf "$NEW"
  mkdir -p "$NEW"
  tar -xzf "$ARCHIVE" -C "$NEW"
  rm -f "$ARCHIVE"

  install -m 600 "$LIVE/.env.production" "$NEW/.env.production"
  install -m 600 "$LIVE/backend/.env.production" "$NEW/backend/.env.production"
  printf '%s\n' "$IMAGE_TAG_ARG" >"$NEW/.image-tag"
  chmod 644 "$NEW/.image-tag"

  # Validate interpolation in the staged copy before touching the live one.
  # --quiet: plain `config` would print resolved secrets.
  log "validating staged Compose configuration"
  local override_args=()
  if [ -f "$OVERRIDE" ]; then
    override_args=(-f "$OVERRIDE")
  fi
  (cd "$NEW" && IMAGE_TAG="$IMAGE_TAG_ARG" docker compose --env-file .env.production \
    -f docker-compose.prod.yml "${override_args[@]}" config --quiet)

  # Backup BEFORE the swap: after this point migrations may run.
  predeploy_backup

  trap on_error ERR

  rm -rf "$PREV"
  mv "$LIVE" "$PREV"
  mv "$NEW" "$LIVE"
  SWAPPED=1
  log "swapped in the new copy; starting the stack"

  compose_up "$LIVE" build
  trap - ERR

  # Keep previous SHA images for rollback; prune only dangling layers.
  docker image prune -f >/dev/null 2>&1 || true
  alert deploy_ok
  log "stack started; waiting for readiness on the runner"
}

case "$MODE" in
  deploy)
    deploy
    ;;
  rollback)
    rollback
    ;;
  *)
    echo "usage: deploy-remote.sh deploy <commit-sha> <archive-sha256>|rollback" >&2
    exit 2
    ;;
esac
