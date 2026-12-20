# Backup and restore

> **Current status (December 2026): there is no production server yet**, so no
> production backup exists. This document plus `scripts/backup.sh` and
> `scripts/restore-drill.sh` are the procedure to enable at provisioning;
> a proven production backup + drill is a release gate, not a description of
> a live system.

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

Redis is **not** backed up: it holds cache, rate limits, sign-in codes and
queues, all reconstructible or short-lived. It does have AOF persistence on
its volume, so a container restart does not lose it.

## Configuration (server only)

Set in `/opt/oraone/.env.production` (see `.env.production.example`):

```text
ORAONE_BACKUP_DIR=/var/backups/oraone
ORAONE_BACKUP_PASSPHRASE_FILE=/etc/oraone/backup.pass
```

- Backup directory: outside the checkout, mode 700, on storage with room for
  the retention below. Keep at least one copy **off the host** — a backup on
  the same disk does not survive disk/host loss. Use
  `ORAONE_BACKUP_POST_COMMAND` (receives the backup path as `$1`) for the
  off-host copy; nothing is uploaded unless the operator configures it.
- Passphrase file: outside the checkout, `chmod 600`, owned by the backup
  user. Generate a long random passphrase and store a copy in the owner's
  password manager — **without it the backups are unrecoverable**. Never put
  the passphrase in Git, GitHub secrets/logs, or either env file.
- `ORAONE_ALERT_WEBHOOK_URL` (optional): pinged with a small JSON status on
  backup success/failure (dead-man's-switch style; see
  [DEPLOYMENT](DEPLOYMENT.md) "Monitoring and alert hooks").

## Schedule and retention

- **Daily** scheduled backup (cron or systemd timer on the host), e.g.:

  ```text
  ORAONE_BACKUP_DIR=/var/backups/oraone
  ORAONE_BACKUP_PASSPHRASE_FILE=/etc/oraone/backup.pass
  30 2 * * *  /opt/oraone/scripts/backup.sh >> /var/log/oraone-backup.log 2>&1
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
  (`ORAONE_BACKUP_KEEP` / `ORAONE_BACKUP_PREDEPLOY_KEEP`). Retention deletes
  only matching `oraone-*.tar.gpg` files inside `ORAONE_BACKUP_DIR`.
- Dry-run any time (checks prerequisites, changes nothing):
  `scripts/backup.sh --dry-run`.

Weekly backup is not a replica: a replica improves recovery time but does not
replace independent backups. Add a managed PostgreSQL replica only after its
cost, retention, failover, and provider support are approved.

## Restore drill (prove it, regularly)

After provisioning, after any backup-script change, and at least monthly:

```bash
ORAONE_BACKUP_PASSPHRASE_FILE=/etc/oraone/backup.pass \
  scripts/restore-drill.sh /var/backups/oraone/oraone-backup-<timestamp>.tar.gpg
```

The drill verifies the checksum sidecar, decrypts to a temp directory,
restores into a **disposable** PostgreSQL container (no published ports, no
production volumes), checks the Alembic revision, pgvector extension and row
counts (`users`, `agents`, `conversations`, `organizations`), lists the
uploads archive, and cleans up. `--dry-run` prints the plan without touching
anything. Record each drill in the evidence section below. A backup that has
never been restore-drilled is an assumption, not a backup.

## Real restore procedure

Use for host loss or an incompatible migration (see
[DEPLOYMENT](DEPLOYMENT.md) "Migration rollback plan"). Expect downtime and
loss of writes since the backup.

1. Provision/prepare the host, check out the release matching the backup
   manifest's `image_tag`, write both env files (`.env.production`,
   `backend/.env.production`) with the **same** `DB_PASSWORD` /
   `REDIS_PASSWORD` / encryption keys as the backed-up system — stored
   integration tokens are unreadable under different keys.
2. Verify the bundle checksum (`sha256sum -c <file>.sha256`), then decrypt:
   `gpg --decrypt --passphrase-file <file> <backup>.tar.gpg | tar -xf -`
   into a private temp directory. Read `manifest.txt`; confirm the Alembic
   revision matches the release you are about to start.
3. Start only PostgreSQL:
   `IMAGE_TAG=<sha> docker compose --env-file .env.production -f docker-compose.prod.yml up -d postgres`
   and wait for it to be healthy.
4. Restore the database (into the empty `oraone` database):
   `docker cp database.dump oraone-prod-postgres:/tmp/ && docker exec oraone-prod-postgres sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -U oraone_admin -d oraone --no-owner --no-privileges /tmp/database.dump'`
5. Restore volumes (uploads must match the database; Caddy volumes restore
   certificates and avoid Let's Encrypt re-issuance):

   ```bash
   for v in oraone_uploads oraone_caddy_data oraone_caddy_config; do
     docker volume create "$v" >/dev/null
     docker run --rm -v "$v:/data" -v "$PWD:/backup:ro" alpine:3.21 \
       sh -c "rm -rf /data/* && tar -xzf /backup/$v.tar.gz -C /data"
   done
   ```

   Check uploads ownership afterwards (UID 1000; see DEPLOYMENT storage note).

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
  (head `0081_rls_force` at the time of writing — always confirm with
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
