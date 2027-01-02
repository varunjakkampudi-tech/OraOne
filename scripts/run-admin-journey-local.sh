#!/usr/bin/env bash
# Run the seeded super-admin journey (e2e/admin-journey.spec.ts) locally.
#
# The same journey already runs in CI inside the `journey:` job of
# .github/workflows/ci.yml (seeded via backend/scripts/seed_dev_users.py
# with per-run random passwords). This script is the local equivalent; it
# never seeds, never invents credentials and refuses non-local targets.
#
# Prerequisites (see the spec header for the full contract):
#   1. Postgres + Redis up, backend migrated and running in
#      ENVIRONMENT=development with ALLOW_DEV_PASSWORD_LOGIN=true.
#   2. Seeded once:  cd backend && SEED_ADMIN_PASSWORD=... \
#        SEED_DEV_PASSWORD=... python scripts/seed_dev_users.py
#   3. Web dev server reachable (Playwright starts one if absent).
#
# Usage:
#   E2E_ADMIN_PASSWORD=... E2E_DEV_PASSWORD=... \
#     bash scripts/run-admin-journey-local.sh [--check]
# --check only verifies tools, env and backend readiness; it runs no test
# and prints no secret values.
set -euo pipefail
cd "$(dirname "$0")/.."

BASE_URL="${E2E_BASE_URL:-http://localhost:5173}"
case "$BASE_URL" in
  http://localhost:*|http://127.0.0.1:*|http://\[::1\]:*) ;;
  *) echo "Refusing non-local E2E_BASE_URL: $BASE_URL" >&2; exit 2 ;;
esac

missing=0
for var in E2E_ADMIN_PASSWORD E2E_DEV_PASSWORD; do
  if [ -z "${!var:-}" ]; then echo "Missing $var (seeded account password)." >&2; missing=1; fi
done
command -v bun >/dev/null || { echo "bun not on PATH." >&2; missing=1; }
[ "$missing" -eq 0 ] || exit 2

# Backend readiness through the web origin's /api proxy when the web server
# is up; if it is not, Playwright will start it and the spec itself checks.
if curl -fsS --max-time 5 "$BASE_URL/api/health/ready" >/dev/null 2>&1; then
  echo "Backend ready via $BASE_URL/api/health/ready"
else
  echo "Backend not reachable via $BASE_URL yet (web server may be down;" \
       "the spec will skip with its reason if the backend stays unreachable)."
fi

if [ "${1:-}" = "--check" ]; then
  echo "Check passed: local target, credentials present (not printed), bun found."
  exit 0
fi

E2E_REAL_BACKEND=1 E2E_BASE_URL="$BASE_URL" \
  bun x playwright test --config e2e/journey.config.ts --project=1280 \
  e2e/admin-journey.spec.ts
