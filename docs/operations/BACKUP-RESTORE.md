# Backup and restore

> **Current status (December 2026): the free beta is live at oraone.in.**
> This document plus `scripts/backup.sh` and `scripts/restore-drill.sh` are
> the backup and restore procedure for the production host; host details are
> kept out of this public repository.

## What is backed up

`scripts/backup.sh` produces one GPG-symmetric-encrypted bundle
(`oraone-backup-<UTC timestamp>.tar.gpg`, mode 600, plus a `.sha256` sidecar)
containing:

- `database.dump` — `pg_dump -Fc` of the `oraone` database, taken inside the
  `oraone-prod-postgres` container (the password never leaves that container);
- `oraone_uploads.tar.gz` — the uploads volume (must be restored together
  with the database; rows reference these files);
- `oraone_caddy_data.tar.gz` / `oraone_caddy_config.tar.gz` — TLS certificates
  and Caddy autosave config;
- `manifest.txt` — creation time, mode, deployed image tag (commit SHA) and
  Alembic revision. No secret values.

The script refuses to write an incomplete backup: every required volume
must exist, each volume archive must pass a gzip/tar integrity check, the
dump must carry the PostgreSQL custom-format header, and the encrypted
bundle is decrypt-listed and checked to contain exactly the five files
above before it is moved into place. One backup runs at a time per backup
directory (a lock file refuses concurrent runs), and an existing output
file is never overwritten.

Redis is **not** backed up: it holds cache, rate limits, sign-in codes and
queues, all reconstructible or short-lived. It does have AOF persistence on
its volume, so a container restart does not lose it.

## Configuration (server only)

Set in `/srv/apps/oraone/app/.env.production` (see `.env.production.example`):

```text
ORAONE_BACKUP_DIR=/var/backups/oraone
ORAONE_BACKUP_PASSPHRASE_FILE=/etc/oraone/backup.pass
```

- Backup directory: an **absolute** path outside the live copy
  (`ORAONE_HOME`, default `/srv/apps/oraone/app`), mode 700, on storage with room for
  the retention below. The script enforces this (symlinks are resolved
  before the check), creates the directory mode 700 when missing, and
  refuses a pre-existing group/other-accessible directory it does not own
  instead of chmodding a shared directory by mistake. Keep at least one
  copy **off the host** — a backup on the same disk does not survive
  disk/host loss. Use `ORAONE_BACKUP_POST_COMMAND` (receives the backup
  path as `$1`) for the off-host copy; nothing is uploaded unless the
  operator configures it. Retention pruning runs only after the
  post-command succeeds, so a broken copy path never reduces local
  redundancy.
- Passphrase file: an **absolute** path outside both the live copy and the
  backup directory, `chmod 600`, owned by the backup user. Both scripts
  refuse an empty file or one with any group/other permission bits.
  Generate a long random passphrase and store a copy in the owner's
  password manager — **without it the backups are unrecoverable**. Never put
  the passphrase in Git, GitHub secrets/logs, or either env file.
- `ORAONE_ALERT_WEBHOOK_URL` (optional): pinged with a small JSON status on
  backup success/failure, including failures that bypass the script's own
  error handling; the URL is passed to curl via stdin, not its argument
  list (dead-man's-switch style; see
  [DEPLOYMENT](DEPLOYMENT.md) "Monitoring and alert hooks").

- `ORAONE_BACKUP_STATUS_URL` + `ORAONE_BACKUP_STATUS_TOKEN` (optional,
  recommended): record each backup and restore-drill outcome in the
  database (`backup_status_records`, migration `0090`) so the Super
  Admin console Backups page shows the last successful backup and
  restore drill with age and staleness warnings (backup stale after
  36 hours, drill stale after 35 days), instead of only reporting
  whether this process can see the backup directory. Set the URL to
  the app's internal endpoint, for example
  `https://oraone.in/api/internal/backup-status`, generate a long
  random token (at least 32 characters), and set the **same** token
  value in the host script environment and in `backend/.env.production`.
  The scripts send it in the `X-OraOne-Backup-Token` header via curl
  stdin config, never in the argument list. Recording is best-effort:
  it never fails a backup or drill, each run records at most once
  (idempotency key per run), and a record that does not arrive leaves
  the console honestly showing stale/never-recorded — never a claimed
  success. With no token configured on the backend the endpoint
  refuses recordings (fail closed). Only the outcome, time, size, mode,
  a plain location label (`ORAONE_BACKUP_LOCATION_LABEL`, default
  `host backup directory` — never a path or URL) and, for drills, the
  Alembic revision are stored; no path or passphrase location is
  recorded. A platform admin can also record a manual backup/drill
  outcome from the console API (`POST /api/super-admin/backup-status`,
  audit-logged).

## Schedule and retention

- **Daily** scheduled backup (cron or systemd timer on the host), e.g.:

  ```text
  ORAONE_BACKUP_DIR=/var/backups/oraone
  ORAONE_BACKUP_PASSPHRASE_FILE=/etc/oraone/backup.pass
  30 2 * * *  /srv/apps/oraone/app/scripts/backup.sh >> /var/log/oraone-backup.log 2>&1
  ```

  Set the variables in the cron/systemd environment itself — do not source
  `.env.production` from cron (values are not guaranteed shell-safe).

- **Pre-deploy** backup: `scripts/deploy-remote.sh` runs
  `scripts/backup.sh --pre-deploy` automatically before every release swap
  and aborts the deploy if backups are unconfigured or fail. The only
  override is `ORAONE_SKIP_PREDEPLOY_BACKUP=1` in `.env.production`, a
  deliberate temporary decision that leaves a migrating release with no
  restore point.
- Retention defaults: newest **14** scheduled + **5** pre-deploy bundles
  (`ORAONE_BACKUP_KEEP` / `ORAONE_BACKUP_PREDEPLOY_KEEP`, each validated as
  an integer from 1 to 10000 — `0`, negative or non-numeric values are
  refused rather than pruning everything). Retention deletes only regular
  files directly inside `ORAONE_BACKUP_DIR` whose names match the exact
  generated pattern for that mode
  (`oraone-backup-<UTC timestamp>.tar.gpg` or
  `oraone-predeploy-<UTC timestamp>.tar.gpg`), plus their `.sha256`
  sidecars. Manually placed files, symlinks, the other mode's backups and
  the backup the current run just wrote are never deleted.
- Dry-run any time (checks prerequisites, changes nothing):
  `scripts/backup.sh --dry-run`. It exits non-zero when a prerequisite a
  real run needs is missing or unsafe (missing tool or passphrase file,
  passphrase permissions, stopped postgres container, output file already
  present), so it can be used as a preflight check; it never sends the
  alert webhook.

Weekly backup is not a replica: a replica improves recovery time but does not
replace independent backups. Add a managed PostgreSQL replica only after its
cost, retention, failover, and provider support are approved.

## Restore drill (prove it, regularly)

After provisioning, after any backup-script change, and at least monthly:

```bash
ORAONE_BACKUP_PASSPHRASE_FILE=/etc/oraone/backup.pass \
  scripts/restore-drill.sh /var/backups/oraone/oraone-backup-<timestamp>.tar.gpg
```

The drill first verifies the checksum sidecar by parsing it — exactly one
entry, naming exactly this backup file, with a matching hash; a sidecar
naming a different file is refused, never handed to `sha256sum -c`. A
missing sidecar (for example an off-host copy made without it) logs a
warning and the drill relies on GPG decryption plus restore verification.
It then decrypts to a temp directory, refuses any bundle that is not
exactly the five regular files `scripts/backup.sh` writes (symlinks,
hardlinks, extra or duplicate entries are rejected before extraction, and
only allowlisted manifest keys/values are printed), integrity-checks all
three volume archives, and restores into a **disposable** PostgreSQL
container with a random name (no network, no published ports, no
production volumes). It checks the restore target really is the
`oraone_drill` database, restores with `pg_restore --exit-on-error`, and
verifies the Alembic revision matches the backup manifest, the pgvector
extension is present, and row counts for `users`, `agents`,
`conversations` and `organizations` are readable. Cleanup removes the
container **and its anonymous data volume** (without that, the restored
production database would remain on the host), refuses to remove a
container it did not create, and fails the drill if cleanup fails.
`--keep` leaves the container for inspection — it holds a restored copy
of production data, so remove it (`docker rm -f -v <name>`, printed by the
script) as soon as inspection is done. `--dry-run` prints the plan,
verifies the checksum sidecar read-only, touches nothing else, and exits
non-zero when a prerequisite is missing or unsafe. Record each drill in
the evidence section below; with status recording configured the
script also records the outcome for the console automatically. A backup that has never been restore-drilled
is an assumption, not a backup.

## Real restore procedure

Use for host loss or an incompatible migration (see
[DEPLOYMENT](DEPLOYMENT.md) "Migration rollback plan"). Expect downtime and
loss of writes since the backup.

1. Provision/prepare the host, check out the release matching the backup
   manifest's `image_tag` (when it is `unknown`, match by the manifest Alembic revision instead), write both env files (`.env.production`,
   `backend/.env.production`) with the **same** `DB_PASSWORD` /
   `REDIS_PASSWORD` / encryption keys as the backed-up system — stored
   integration tokens are unreadable under different keys.
2. Prove this exact bundle first: run the restore drill above against it.
   That verifies the checksum sidecar (when present), decryption, bundle
   contents and a full disposable restore before anything production is
   touched. Then decrypt into a private temp directory
   (`work="$(mktemp -d)"; chmod 700 "$work"`):
   `gpg --batch --yes --decrypt --passphrase-file <file> --output "$work/bundle.tar" <backup>.tar.gpg`,
   list it (`tar -tvf "$work/bundle.tar"` — exactly the five regular files
   `manifest.txt`, `database.dump`, `oraone_uploads.tar.gz`,
   `oraone_caddy_data.tar.gz`, `oraone_caddy_config.tar.gz`, no links or
   extra entries; stop if anything else appears), and extract with
   `tar --no-same-owner --no-same-permissions -xf "$work/bundle.tar" -C "$work"`.
   Read `manifest.txt`; confirm the Alembic revision matches the release
   you are about to start. Integrity-check every volume archive
   (`tar -tzf` on each `.tar.gz`) **before** deleting anything in step 5,
   so a corrupt archive is discovered while the current volumes are still
   intact.
3. Start only PostgreSQL:
   `IMAGE_TAG=<sha> docker compose --env-file .env.production -f docker-compose.prod.yml up -d postgres`
   and wait for it to be healthy. Confirm no application container is
   running against this database (`docker ps` must not list the backend,
   workers, frontend or Caddy containers): restoring over a live database
   that the app is writing to corrupts both copies. On an existing host,
   stop the stack first and start only PostgreSQL.
4. Guard the target, then restore the database. The `oraone` database
   must be empty — `pg_restore` into a populated database merges two
   schemas instead of restoring one. Verify, and stop if either check
   fails (dropping/recreating a populated database is a separate,
   deliberate decision, not part of this procedure):

   ```bash
   [ "$(docker inspect -f '{{.Name}}' oraone-prod-postgres)" = "/oraone-prod-postgres" ]
   tables="$(docker exec oraone-prod-postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -U oraone_admin -d oraone -tA -c "SELECT count(*) FROM pg_tables WHERE schemaname = '\''public'\''"')"
   [ "$tables" = "0" ] || { echo "oraone database is not empty ($tables public tables); refusing to restore over it" >&2; exit 1; }
   docker cp "$work/database.dump" oraone-prod-postgres:/tmp/
   docker exec oraone-prod-postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore --exit-on-error -U oraone_admin -d oraone --no-owner /tmp/database.dump'
   ```

5. Restore volumes (uploads must match the database; Caddy volumes restore
   certificates and avoid Let's Encrypt re-issuance). Only the three named
   volumes, only after the step 2 integrity checks passed:

   ```bash
   for v in oraone_uploads oraone_caddy_data oraone_caddy_config; do
     docker volume create "$v" >/dev/null
     docker run --rm -v "$v:/data" -v "$work:/backup:ro" alpine:3.21 \
       sh -c "find /data -mindepth 1 -maxdepth 1 -exec rm -rf {} + && tar -xzf /backup/$v.tar.gz -C /data"
   done
   ```

   (`find … -mindepth 1` also removes dotfiles, which `rm -rf /data/*`
   would leave behind.) Check uploads ownership afterwards (UID 1000; see
   DEPLOYMENT storage note). Remove the decrypted temp directory
   (`rm -rf "$work"`) once the restore is verified — it holds a plaintext
   copy of the production database.

6. Start the full stack (Step 3 in [DEPLOYMENT](DEPLOYMENT.md)), then verify:
   `/api/health/ready`, sign-in code delivery, a known workspace's documents,
   and the Alembic revision. Do **not** run `alembic upgrade head` against a
   restored database until target identity and revision are verified — the
   `migrate` service will do it on stack start, which is correct only when
   the release matches the backup.
7. Record timestamp, backup file, revision, duration and operator below.

## Release and recovery workflow

<!-- diagram: docs/diagrams/release-recovery.mmd -->

```mermaid
flowchart TD
  Source[Verified source revision] --> Gates[Validation gates]
  Gates --> Backup[Verified backup]
  Backup --> Config[Compose configuration check]
  Config --> Migration[Reviewed migration]
  Migration --> Deploy[Controlled deployment]
  Deploy --> Smoke[Health and smoke tests]
  Smoke --> Decision{GO or NO-GO}
  Decision -->|GO| Observe[Monitor and record evidence]
  Decision -->|NO-GO| Rollback[Restore prior image or reviewed schema rollback]
  Rollback --> Verify[Verify recovery]
  Verify --> Observe
```

## Drill evidence

Dated results. Each entry says what was run and what it does not prove.

- **2026-12-28, synthetic bundle drill (not production, no production
  data).** A bundle in the exact five-file format `scripts/backup.sh`
  writes was built from synthetic content (500 synthetic rows behind a
  `PGDMP` header, three synthetic volume archives, a synthetic manifest),
  GPG-encrypted (AES256, throwaway passphrase) with a `.sha256` sidecar,
  then restored on the other side: checksum verified, decryption succeeded,
  exactly the five expected entries were present, all three volume archives
  passed integrity listing, the dump header matched, and the restored row
  count (500) and SHA-256 of the synthetic payload matched the source.
  This proves the bundle format, encryption, checksum and extraction path
  end to end on a clean machine. It does **not** prove `pg_restore` of the
  real schema (no Docker/PostgreSQL was available in that environment), the
  production schedule, the passphrase file, or an off-host copy — those
  remain operator items on the host, and the monthly drill against a real
  production bundle is still required.
- **2026-12-24, production pre-deploy dumps (partial evidence only).**
  Two manual-route deploys that day took gzip-verified pre-deploy
  database dumps before the swap (16:00 and 19:47 IST, about 28 KB
  each) and retained rollback images. That proves a restore point
  existed for those releases. It does **not** prove the encrypted
  bundle path in this document: the dumps were not recorded as
  `oraone-predeploy-<timestamp>.tar.gpg` bundles, and there is still
  no recorded evidence of the daily schedule, the passphrase file,
  an off-host copy, or a restore drill against a production bundle.
  Those remain open until an operator runs and records them on the
  host (host access with a pinned host key is required; do not bypass
  host-key checking to collect this evidence).
- **2026-10-18, scratch database (not production).** A throwaway pgvector/pg16 container
  was seeded with two tables and a foreign key (500 and 5,000 rows). It was dumped with
  `pg_dump -Fc` and restored into a second database with `pg_restore`. Row counts,
  an MD5 checksum over the message bodies and the foreign key all matched.
  This proves the dump and restore tooling works on this pg major version.
  It does **not** prove the production backup, its schedule, its passphrase handling,
  or a restore of the real schema. Those remain open until the scheduled drill runs
  against the production backup (see the owner blocker list).
- **Migration rollback is not proven for the current schema.** The October
  rehearsal below covered migrations up to 0063; the chain has since moved on
  (head `0088_chunks_org_not_null` at the time of writing — always confirm with
  `alembic heads`). No down-migration of the current head has been exercised
  against a restored database, so a release that includes a migration can
  only be rolled back by restoring a backup.
- **2026-10-18, migration rollback rehearsal (scratch database, not production).** A clean
  export of the committed backend was run against an empty pgvector/pg16 container. Results:
  upgrade to head passed; downgrade from head to 0061 and upgrade again passed; a downgrade from
  0063 to 0043 passed. A full downgrade to base is refused by design: migration
  `0043_drop_voice_platform` is one-way. Rolling back past 0043 needs a pre-migration backup.
  Migrations 0044 to 0063 were reversible in this rehearsal. That says
  nothing about later migrations: each newer downgrade still needs its own
  rehearsal and data-loss review before a live rollback.
