# Production deployment

> **Current status (December 2026): the free beta is live at oraone.in**,
> deployed manually by the owner from `main`. Host and provider details are
> kept out of this public repository.

This guide deploys the production stack defined in
[`docker-compose.prod.yml`](../../docker-compose.prod.yml) on one server. Every
variable named here is listed in [CONFIGURATION](CONFIGURATION.md). Values are
never written in this document.

## What runs

| Container              | Image source                                              | Role                                                                                                                                                              |
| ---------------------- | --------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `oraone-prod-proxy`    | `caddy:2.11.7-alpine` with [`Caddyfile`](../../Caddyfile) | The only public entry point. Ports 80 and 443. Obtains the TLS certificate for `CADDY_DOMAIN`. Sends `/api/*` to the backend and everything else to the web app.  |
| `oraone-prod-frontend` | [`frontend.Dockerfile`](../../frontend.Dockerfile)        | Web application (Node server on port 8080). Not published.                                                                                                        |
| `oraone-prod-backend`  | [`backend/Dockerfile`](../../backend/Dockerfile)          | API under Gunicorn (port 8000). Not published. Runs `alembic upgrade head`, then starts.                                                                          |
| `oraone-prod-workers`  | same image as backend                                     | Runs `worker.py`: the workflow scheduler and the webhook outbox. No HTTP port.                                                                                    |
| `oraone-prod-migrate`  | same image as backend                                     | One-shot. Runs `alembic upgrade head`. The API and workers start only after it exits with code 0.                                                                 |
| `oraone-prod-postgres` | `pgvector/pgvector:pg16`                                  | Database. Not published.                                                                                                                                          |
| `oraone-prod-redis`    | `redis:7.4.11-alpine`                                     | Shared cache, rate limits, sign-in codes. Not published. Password required (`--requirepass`), AOF persistence on `oraone_redis_data`, `noeviction` memory policy. |

The production host setup (DNS, firewall and rollback status) is described in
[HOSTINGER-DEPLOYMENT](../HOSTINGER-DEPLOYMENT.md). The image tags above are
those in `docker-compose.prod.yml`.

Only Caddy publishes ports. The `scripts/` folder is excluded from the backend image
(see `backend/.dockerignore`), so run operator scripts from a checkout of the repository,
not inside a container.

## Before you start

1. **A domain name.** Create a DNS record for the public host name. Point it at the
   server. Ports 80 and 443 must be reachable from the internet, because Caddy uses
   them to obtain the certificate.
2. **Accounts you will need.** These are needed for the features you enable:
   - PostgreSQL is in the stack. No external account is needed.
   - An OpenRouter account, for AI replies (required; the startup check refuses to start without it).
   - A Resend account (primary) or SMTP mail account (fallback), for sign-in codes (one of them is required in practice).
   - A Twilio account, for SMS, WhatsApp, AI Voice and outbound calls (optional).
   - A Meta developer app, for WhatsApp Cloud API and Instagram (optional).
   - Google Cloud OAuth clients, for Google Drive, Google Calendar and Google Sheets (optional).
   - Slack, Notion and HubSpot OAuth apps (optional).
   - An ElevenLabs account, for more natural spoken replies on AI Voice (optional).
   - A Stripe account (not needed for the free beta; billing stays off with
     `ORAONE_FREE_ACCESS_ONLY=true`, the default, and there is no paid checkout).
   - A Cloudflare account for Turnstile CAPTCHA (optional; only if you want
     CAPTCHA — set `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`. Without
     them, rate limits and email-code sign-in apply as before).
3. **A server** with Docker and Docker Compose, and a clone of this repository at the
   release you are deploying. Check the release tag or commit before you build.

## Step 1: write the two environment files on the server

**Env-file contract — one name everywhere: `.env.production`.** There is no
production `.env` and no `backend/.env`; do not create them. Compose reads
exactly two files, both on the server only, both `chmod 600`, both git-ignored:

- **`.env.production`** (passed with `--env-file`) supplies the values Compose uses to
  build the stack: `DB_PASSWORD`, `REDIS_PASSWORD`, `OPENROUTER_API_KEY`,
  `TRUSTED_PROXY_IPS`, `CADDY_DOMAIN`, the backup/alert hooks, and optionally the
  `*_MEMORY_LIMIT` / `*_CPU_LIMIT` resource limits. Start from
  [`.env.production.example`](../../.env.production.example).
- **`backend/.env.production`** is read by the migrate, backend and workers containers
  through `env_file`. It holds the application settings: `JWT_SECRET_KEY`,
  `FRONTEND_URL`, `APP_URL`, `CORS_ORIGINS`, `SMTP_*`, `OPENROUTER_*`, `UPLOAD_DIR`
  and the optional provider settings. Start from
  [`backend/.env.production.example`](../../backend/.env.production.example).

`DB_PASSWORD`, `REDIS_PASSWORD` and `OPENROUTER_API_KEY` must be **identical in both
files** (Compose builds `DATABASE_URL` / `REDIS_URL` from the root file and overrides
the backend file). `DB_PASSWORD` and `REDIS_PASSWORD` must use URL-safe characters
only — generate each with `python3 -c "import secrets; print(secrets.token_hex(32))"`.

The deploy script copies both files from the live copy into every new release and
refuses to deploy if either is missing, so they are written once at provisioning and
edited in place in `/srv/apps/oraone/app` afterwards.

Set these in production (see [CONFIGURATION](CONFIGURATION.md) sections 1 to 5):

- `ENVIRONMENT=production`. Compose also forces this value, so the stack always runs in production mode.
- `JWT_SECRET_KEY`: at least 32 characters, random. Generate it with
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `CORS_ORIGINS`: the exact public origin of the web app, for example `https://<your-domain>`.
- `FRONTEND_URL` and `APP_URL`: the same public origin. Without them, links point to `localhost`.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_SSL`.
- `UPLOAD_DIR`: set this to a directory the container user can write, for example the path the volume uses (`/var/lib/oraone/uploads`). Compose already sets it.
- `ALLOW_DEV_PASSWORD_LOGIN`: leave unset or `false`.
- `ORAONE_FREE_ACCESS_ONLY`: leave at the default (`true`, free beta, no paid
  checkout) until legal approval, a production server and a payment provider
  are all ready — see [DECISIONS](../DECISIONS.md).
- `AI_DAILY_USD_CAP` / `AI_MONTHLY_USD_CAP`: optional per-organization AI spend
  caps in USD; defaults are `1` (US$1/day) and `5` (US$5/month). Free-plan AI
  use is also capped at 100 messages/day and 250,000 tokens/month.
- `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET_KEY`: optional Cloudflare Turnstile
  CAPTCHA. Set both to enable it; leave both unset to keep only the existing
  rate-limit and email-code protections. The secret key goes in the server env
  file / secret store only.
- `INTEGRATIONS_ENCRYPTION_KEY`: set it explicitly (a Fernet key) if you use integrations, so that rotating `JWT_SECRET_KEY` does not make stored integration tokens unreadable.
- `ORAONE_OPERATOR_ALERT_WEBHOOK_URL`: optional operator paging webhook for
  operational alerts (error-rate breach, stale worker, unacknowledged security
  events). Set it in `backend/.env.production` to an https receiver you control;
  unset means alerts are recorded in the console only and nobody is paged. Treat
  the URL as a secret. See "Monitoring" below.
- Provider settings only if you use that feature: the Twilio, Meta and Google groups.
  For Twilio, `PUBLIC_API_BASE_URL` must be `https://<your-domain>` and is required by the startup check.

Keep both files out of Git. Do not paste them into chat, tickets or logs.

## Step 2: check the interpolation without printing secrets

```bash
IMAGE_TAG="$(git rev-parse HEAD)" docker compose --env-file .env.production -f docker-compose.prod.yml config --quiet
```

`IMAGE_TAG` is the commit SHA being deployed; it tags the
`oraone-backend:<sha>` / `oraone-frontend:<sha>` images and is required —
Compose refuses to interpolate without it, so a release can never silently
reuse a stale `latest` tag. The automated deploy passes the SHA for you.

Use `--quiet`. Without it, `docker compose config` prints the resolved configuration,
including passwords and keys, so do not run it without `--quiet` in a shared terminal
or log.

If a required variable is missing, Compose stops with a message that names it.

## Step 3: build and start

```bash
IMAGE_TAG="$(git rev-parse HEAD)" docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
echo "$(git rev-parse HEAD)" > .image-tag   # record what is live (deploy script does this)
```

Startup order, enforced by Compose:

1. `postgres` and `redis` start. Both must report healthy.
2. `migrate` runs `alembic upgrade head`. The stack waits until it exits with code 0. If it fails, nothing else starts. Read its logs with `docker compose ... logs migrate`.
3. `backend` and `workers` start. The backend's own start command also runs `alembic upgrade head`, which does nothing when the schema is current.
4. `frontend` starts.
5. `proxy` (Caddy) starts once `backend` and `frontend` are healthy.

Every service has a healthcheck (postgres `pg_isready`, redis authenticated
`PING`, backend `/api/health/ready`, workers process liveness, frontend HTTP,
proxy Caddy admin API; `migrate` is one-shot and succeeds by exiting 0),
CPU/memory limits (tunable via `*_CPU_LIMIT` / `*_MEMORY_LIMIT` in
`.env.production`; defaults assume a host with at least 4 GB RAM), and
json-file log rotation (10 MB × 5 files per container).

If the API refuses to start, the log names the missing settings by name and not their values, for example
`Refusing to start: incomplete configuration for a production-like environment. Missing or invalid settings (values not shown): ...`.
Fix the named settings and run the same command again. The startup checks are described in section "Startup checks" below.

## Step 4: verify

Replace `<your-domain>` with the public host name.

```bash
curl -fsS https://<your-domain>/api/health          # liveness: {"status":"ok",...}
curl -fsS https://<your-domain>/api/health/ready    # readiness: 200 when database and cache are reachable
```

- `/api/health` only reports that the process is up.
- `/api/health/ready` returns 503 with a body that lists each check when the database is unreachable, Redis is missing or unreachable, or another required dependency is down. The backend container's health check uses this endpoint.

Then check the other containers:

```bash
IMAGE_TAG="$(cat .image-tag)" docker compose --env-file .env.production -f docker-compose.prod.yml ps
IMAGE_TAG="$(cat .image-tag)" docker compose --env-file .env.production -f docker-compose.prod.yml logs --tail=100 backend workers
```

Confirm, in the logs, that the backend does not report `Redis unavailable` or `not initialised`.

Finally, confirm that development shortcuts are off:

- `ENVIRONMENT` is `production` in the running container.
- `ALLOW_DEV_PASSWORD_LOGIN` is unset or `false`.
- No development accounts were seeded. The seed script refuses to run outside development, so this should hold.

## Step 5: confirm the proxy address for rate limits

The API trusts `X-Forwarded-For` only when the request comes from an address listed in
`TRUSTED_PROXY_IPS`. The proxy has a **pinned address** on the Compose network
(`172.28.0.10`, subnet `172.28.0.0/24` in `docker-compose.prod.yml`), so set exactly
this in both env files and it stays correct across container recreations:

```text
TRUSTED_PROXY_IPS=172.28.0.10
```

Verify after the first start (the address must match; if the `172.28.0.0/24` subnet
collides with another network on the host, change the subnet, the proxy
`ipv4_address` and `TRUSTED_PROXY_IPS` together):

```bash
docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' oraone-prod-proxy
```

A symptom of a wrong value is that rate limits affect all users at once. See
[RUNBOOK](RUNBOOK.md) section 10.

## Step 6: connect the provider webhooks

Provider webhooks need a public HTTPS URL that reaches the proxy. The application
builds the signed URLs from `PUBLIC_API_BASE_URL` (Twilio), so that value must match
the public origin exactly, with `https://` and no trailing path.

| Provider                                   | Console URL to configure (replace `<public-origin>`)                              | Server settings                                                                         |
| ------------------------------------------ | --------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| Twilio messaging (SMS, WhatsApp)           | `<public-origin>/api/channels/twilio/inbound`                                     | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `PUBLIC_API_BASE_URL`                        |
| Twilio voice (inbound calls)               | `<public-origin>/api/voice/inbound`; speech turns use `/api/voice/gather`; set the number's status callback to `<public-origin>/api/voice/status` so ended calls settle to their actual duration | same, plus `TWILIO_PHONE_NUMBER` for outbound calls |
| Twilio call status                         | `<public-origin>/api/voice/status` (set by the application when it places a call) | same                                                                                    |
| Meta WhatsApp Cloud API                    | `<public-origin>/api/channels/meta/inbound`                                       | `META_WHATSAPP_APP_SECRET`, `META_WHATSAPP_VERIFY_TOKEN`, `META_WHATSAPP_ACCESS_TOKEN`  |
| Meta Instagram                             | `<public-origin>/api/channels/meta_instagram/inbound`                             | `META_WHATSAPP_APP_SECRET`, `META_WHATSAPP_VERIFY_TOKEN`, `META_INSTAGRAM_ACCESS_TOKEN` |
| Inbound email (your mail provider's relay) | `<public-origin>/api/channels/email/inbound` with header `X-Email-Inbound-Secret` | `EMAIL_INBOUND_SECRET`                                                                  |

OAuth providers (Google Drive, Google Calendar, Google Sheets, Slack, Notion, HubSpot) need
a registered redirect URI that matches the server setting exactly:

| Provider                                               | Redirect URI to register                           | Server setting                                             |
| ------------------------------------------------------ | -------------------------------------------------- | ---------------------------------------------------------- |
| Google Drive                                           | `<public-origin>/api/integrations/google/callback` | `GOOGLE_REDIRECT_URI`                                      |
| Google Calendar, Google Sheets, Slack, Notion, HubSpot | `<public-origin>/api/integrations/oauth/callback`  | `<PREFIX>_REDIRECT_URI` (for example `SLACK_REDIRECT_URI`) |

The default redirect values point to `localhost`. Set each one you use. See
[CONFIGURATION](CONFIGURATION.md), sections 9 and 13.

Notes:

- Meta's console handshake (GET) returns the challenge only when the verify token matches `META_WHATSAPP_VERIFY_TOKEN`.
- The Twilio signature covers the full URL, including the query string. Configure Twilio with the exact URLs the application generates.
- Provider consoles have their own requirements, for example for app review and HTTPS certificates. Those are outside this repository. Check the provider's current documentation.
- Telegram is served at `<public-origin>/api/channels/telegram/<bot-token>/inbound`. The bot token is part of the URL path. The repository's `Caddyfile` does not enable access logging. Keep any proxy logs that you add private.

## Startup checks

`backend/app/core/startup_checks.py` runs when the API starts, and refuses to start
when `ENVIRONMENT` is `production`, `prod` or `staging` and any of these is missing:

- `JWT_SECRET_KEY`, at least 32 characters.
- If any `TWILIO_*` setting is set: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `PUBLIC_API_BASE_URL` starting with `https://`. The optional `TWILIO_API_KEY_SID` / `TWILIO_API_KEY_SECRET` pair (both or neither) is preferred for REST calls only; inbound/status webhooks still need a valid `TWILIO_AUTH_TOKEN` for signature validation, because an API key secret cannot verify `X-Twilio-Signature`.
- If `META_WHATSAPP_ACCESS_TOKEN` or `META_INSTAGRAM_ACCESS_TOKEN` is set: `META_WHATSAPP_APP_SECRET`.
- `OPENROUTER_API_KEY`.

Separately, `CORS_ORIGINS` is required in these environments and is checked when the
app is built. The check does not run in development, so local runs need no provider secrets.

Not checked at startup (set them yourself, see CONFIGURATION section 16): database
URL, Redis, SMTP, `FRONTEND_URL`, `APP_URL`, `UPLOAD_DIR`, `GOOGLE_REDIRECT_URI`,
`TRUSTED_PROXY_IPS` (Compose requires it, the application does not).

## Storage and backups

Uploaded documents are stored on the `oraone_uploads` volume, mounted at
`/var/lib/oraone/uploads` in both the backend and workers containers. Back up this
volume together with the database. See [backup and restore](BACKUP-RESTORE.md).

**Check ownership before accepting uploads.** The application runs as user `oraone`
(UID 1000). The storage code refuses an upload directory that is not owned by the
process user on Linux. `backend/Dockerfile` does not create `/var/lib/oraone/uploads`,
so a newly created named volume may be owned by root. Confirm it after the first start:

```bash
IMAGE_TAG="$(cat .image-tag)" docker compose --env-file .env.production -f docker-compose.prod.yml exec backend ls -ld /var/lib/oraone/uploads
```

The owner should be UID 1000 (`oraone`); `backend/Dockerfile` now creates the mount
point with that ownership so a fresh named volume inherits it. If it is not, fix the
ownership of the volume on the host (or in a one-off container run as root) before
users upload documents. This was not tested against a running stack in this review.

The Caddy certificates are stored on `oraone_caddy_data` and its autosave config on
`oraone_caddy_config`. Losing `oraone_caddy_data` makes Caddy request new
certificates, which can hit Let's Encrypt limits if repeated. `scripts/backup.sh`
archives both volumes together with the database and uploads. All volume names are
pinned in `docker-compose.prod.yml` so backups do not depend on the Compose project
(directory) name.

## Updating (automated deploy)

Production deploys are manual and gated, end to end:

1. Merge/promote to `main`. CI (`.github/workflows/ci.yml`) runs on the push.
2. Dispatch **Deploy production** (`.github/workflows/deploy.yml`) from the Actions
   tab, on `main`. The `verify-ci` job refuses to proceed unless CI has a completed,
   successful run for the **exact commit SHA** being deployed — no override.
   Dispatching from any other branch does not fail: both jobs are skipped by their
   `if: github.ref == 'refs/heads/main'` conditions and nothing deploys, so confirm
   the jobs actually ran rather than trusting a green/skipped run.
3. The `deploy` job declares `environment: production`. That only waits for owner
   approval if **required reviewers** are configured for the `production`
   environment in GitHub **Settings → Environments** — that setting lives in
   GitHub, not in this repository, and nothing in the workflow creates or checks
   it. Without required reviewers the deploy proceeds with no approval gate.
4. The workflow connects over SSH with `StrictHostKeyChecking=yes` against the
   **pinned host key** in the `DEPLOY_KNOWN_HOSTS` secret. It never runs
   `ssh-keyscan` at deploy time; see the workflow header for how to capture and
   verify the pinned key out-of-band when provisioning or rebuilding the server.
5. On the host, `scripts/deploy-remote.sh deploy <sha> <archive-sha256>`
   (the workflow asserts the checkout is exactly the CI-verified SHA, archives
   that commit, and the host verifies the archive SHA-256 before extracting —
   a missing or mismatched checksum refuses the deploy):
   - copies `.env.production` and `backend/.env.production` into the staged release,
   - validates Compose interpolation (`config --quiet`),
   - takes an **encrypted pre-deploy backup** (database + uploads + Caddy volumes,
     `scripts/backup.sh --pre-deploy`) and aborts before touching the live copy if
     backups are not configured or the backup fails. Two paths skip the backup
     instead of aborting: the postgres container is not running (first deploy — or
     a crashed database, in which case there is no restore point either), and
     `ORAONE_SKIP_PREDEPLOY_BACKUP=1` in the live `.env.production`, a deliberate
     temporary override that leaves a schema migration with no restore point.
     Remove the override immediately after such a deploy,
   - swaps the staged copy into `/srv/apps/oraone/app` (the old live copy becomes
     `/srv/apps/oraone/app-prev`, replacing any earlier one), records the SHA in
     `.image-tag`, and starts the stack with `IMAGE_TAG=<sha>` (images
     `oraone-backend:<sha>`, `oraone-frontend:<sha>`; the `migrate` service runs
     `alembic upgrade head` before the API/workers start),
   - prunes dangling images (`docker image prune -f`) as soon as the stack has
     started — before readiness is proven in step 6. Tagged previous-release
     images are kept, but dangling layers are already gone if rollback follows.
6. The workflow polls `https://oraone.in/api/health/ready` for up to 2 minutes. On
   failure it runs the rollback below automatically. The domain is **hardcoded**
   in the workflow, not read from `CADDY_DOMAIN` or a secret: if the public domain
   ever changes, update `deploy.yml` in the same change or readiness will poll
   the old host and roll back a healthy deploy.

### One-time owner setup: pinned deploy host key

The deploy refuses to run until the `production` environment holds
`DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` and `DEPLOY_KNOWN_HOSTS`.
Capture the pinned key only from a trusted session — never `ssh-keyscan`
from an unverified network path:

1. Open the server console in the cloud provider dashboard (or an SSH
   session whose fingerprint you already verified) and run
   `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` to note the
   fingerprint, then `cat /etc/ssh/ssh_host_ed25519_key.pub`.
2. In GitHub: repository **Settings → Environments → production →
   Environment secrets**, add `DEPLOY_KNOWN_HOSTS` with one line:
   `<deploy-host> ssh-ed25519 <public-key-from-step-1>`. The host part
   must match `DEPLOY_HOST` exactly.
3. Add/confirm the other three secrets the same way, then dispatch
   **Deploy production** from `main` and approve the environment gate.
   A wrong pin fails closed with a host-key verification error and
   deploys nothing; re-check step 1 instead of weakening the check.

**Host provisioning is a prerequisite, not part of the deploy.**
`scripts/deploy-remote.sh` refuses to run unless `/srv/apps/oraone/app` already exists
with both `.env.production` and `backend/.env.production` in place, so the
automated path cannot bootstrap a fresh server. Provision first: install
Docker with Compose, create `/srv/apps/oraone/app` writable by the deploy user (who must
also be able to run Docker), place a checkout and the two env files there
(Step 1), configure the backup directory and passphrase file
([BACKUP-RESTORE](BACKUP-RESTORE.md)), and bring the stack up once with
Step 3. Only then can the workflow deploy over it.

There is no exact manual equivalent of the automated deploy. Checking out the
release on the host, running the pre-deploy backup, then the Step 3 command
and writing the SHA to `.image-tag` reaches a running stack, but it skips the
exact-SHA CI gate, the archive checksum, the staged copy with env files copied
in, and the `/srv/apps/oraone/app-prev` swap — so it leaves no one-command rollback
copy, and a failure mid-build can leave the live directory half-updated. Use
it only for first provisioning or when the workflow itself is unavailable.

## Rollback

`scripts/deploy-remote.sh rollback` (also run automatically when readiness fails)
swaps `/srv/apps/oraone/app-prev` back into place and restarts it with its recorded
`.image-tag`. It first tries the **previous release's exact images** without
building; if those images are missing from the host it falls back to rebuilding
from the previous copy's source, which can resolve different base images or
dependencies than the original release and needs network access. The failed
copy is kept at `/srv/apps/oraone/app-failed` for inspection (replacing any earlier
failed copy).

Rollback is **one-shot**: it moves `/srv/apps/oraone/app-prev` into place, so afterwards
there is no previous copy and a second rollback fails; each deploy likewise
keeps only one previous generation. Recovery is also driven by the **new**
release's code — the workflow runs the checked-out (new) `deploy-remote.sh`
for the readiness rollback, and the in-deploy error trap is the new script
already loaded on the host — so a defect in the new deploy script can break
its own rollback. Keep host shell access available as the fallback.

**Rollback restarts previous code only. It does not downgrade the database schema.**
Whether that is safe depends on the release's migrations — see the plan below.
Never delete the previous SHA's images or `/srv/apps/oraone/app-prev` until the new release
has been healthy long enough that rollback is no longer plausible.

## Migration rollback plan

Migrations run forward-only in the deploy path (`alembic upgrade head` in the
`migrate` service). Decide per release, **before dispatching**:

1. **No migration, or additive-only migration** (new tables/columns/indexes the old
   code ignores): code rollback above is sufficient. This is the preferred shape —
   split schema changes into expand (additive, this release) and contract (drop/
   rename, a later release after the old code is gone).
2. **Incompatible migration** (dropped/renamed column, changed type, backfill the old
   code cannot read): code rollback alone will break. The recovery path is restoring
   the **pre-deploy backup** taken in step 5 above, per
   [BACKUP-RESTORE](BACKUP-RESTORE.md), accepting loss of writes since the backup.
   Announce downtime, stop writes first (stop `backend`/`workers`), restore database
   and uploads together, then start the previous release. Note the automatic
   readiness rollback may already have restarted the previous code against the
   migrated schema before you intervene — stop it before restoring, and do not
   treat that restart as a safe holding state.
3. **Downgrade scripts** (`alembic downgrade`) are a last resort, not the plan: they
   are only usable if that specific downgrade was rehearsed against a restored copy
   (see drill evidence in [BACKUP-RESTORE](BACKUP-RESTORE.md); a full downgrade to
   base is refused by design at migration `0043_drop_voice_platform`). Never run an
   unrehearsed downgrade against production.

Before dispatching any release with an incompatible migration: confirm backups
are configured (so the deploy will not abort — or worse, skip via
`ORAONE_SKIP_PREDEPLOY_BACKUP=1` or a stopped postgres container), and run
`scripts/restore-drill.sh` against the most recent scheduled backup. The
pre-deploy backup itself cannot be confirmed or drilled before dispatch: it is
taken during the deploy, after dispatch, and migrations run immediately after
the swap with no pause to verify it. If that backup fails the deploy aborts
before the swap; the drill beforehand is what proves the restore path works.

## Monitoring and alert hooks

No monitoring account is created by this repository. The hooks below are
unproven until each one is wired up and test-fired against the live beta;
record that dated evidence here when it happens. Wire them up in order:

1. **Uptime/readiness:** point any external uptime checker (owner's choice of
   provider, or a cron on another host) at `https://oraone.in/api/health/ready`
   every 1–5 minutes, alerting on non-200. `/api/health` is liveness only (process
   up, dependencies unchecked) — alert on `ready`, not `health`. Do not expose any
   other health/admin endpoint publicly; the Caddy admin API stays inside its
   container.
2. **Backup/deploy dead-man's switch:** set `ORAONE_ALERT_WEBHOOK_URL` in
   `.env.production` to a webhook that alerts when a ping is _missed_ (and on
   explicit failure status). The two scripts POST different small JSON payloads
   (no secrets, no user data): `scripts/backup.sh` sends `event`
   (`oraone_backup`), `mode` (`scheduled`/`predeploy`), `status` (`ok`/`failed`)
   and `timestamp`; `scripts/deploy-remote.sh` sends `event` (`oraone_deploy`),
   `status` (`deploy_ok`/`deploy_failed`/`rollback_ok`) and `image_tag`, with no
   timestamp. Read the deploy statuses narrowly: `deploy_ok` fires when the
   stack has started on the host, **before** the workflow's readiness poll, so
   it can be followed by an automatic rollback (`rollback_ok`); and failures
   before the swap — checksum mismatch, missing env files, Compose validation,
   backup abort — plus workflow-side failures (CI gate, missing secrets, SSH)
   send **no** `deploy_failed` at all. A missed-ping alert plus the Actions run
   result are the reliable signals; the webhook alone is not. Schedule
   `scripts/backup.sh` daily (cron/systemd timer, with
   `ORAONE_ALERT_WEBHOOK_URL` in its environment) so a missed ping means the
   backup or the host died.
3. **Operator alert paging:** set `ORAONE_OPERATOR_ALERT_WEBHOOK_URL` in
   `backend/.env.production` to an https webhook that reaches the operator
   (chat/paging/incident tooling). Alert evaluation runs every
   `ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS` (default 300) in the worker and
   API processes with one runner per pass, and pages on firing, escalation,
   a still-firing reminder after `ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS`
   (default 3600), and resolution after a firing page. The payload carries
   alert kind, severity, counts and timestamps only. Delivery outcome is
   recorded on the alert (`GET /api/super-admin/alerts`, `last_page_*` fields):
   `not_configured` means no URL was set and nobody was paged. Test-fire after
   setting it: `POST /api/super-admin/alerts/evaluate-all` as a platform admin
   and confirm the receiver got the payload for any firing alert, or set the
   URL before the next firing alert and watch the first real page. This is
   separate from the backup/deploy dead-man's switch above, which stays the
   signal for host/worker death.
4. **Host/container checks:** alert on disk usage (backups + images + logs),
   container restarts/unhealthy status (`docker compose ps`), Redis memory
   (`noeviction` means writes fail loudly when full — see RUNBOOK), and TLS
   certificate expiry (Caddy renews automatically; alert if < 14 days remain).
5. **Log shipping (optional, later):** containers log to Docker json-file with
   rotation (10 MB × 5). If central logs are wanted, add a log driver/agent at the
   host level (e.g. Docker `journald`/`syslog` driver or a vector/fluent-bit
   sidecar) rather than changing application code. Keep the privacy rule: backend
   logs never contain contact details or secrets, and Caddy access logging stays
   **off** (the Telegram webhook URL contains the bot token).

## Release gate

Complete the [release checklist](RELEASE-CHECKLIST.md) before routing live traffic.
The checks in this document confirm that the stack starts. They do not prove that
provider webhooks, email delivery or backups work. Test each one before launch.
