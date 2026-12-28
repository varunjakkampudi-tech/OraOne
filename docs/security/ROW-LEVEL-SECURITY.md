# PostgreSQL row-level security (RLS) — staged plan

Tenant isolation is enforced today by application queries
(`organization_id` filters, org resolved server-side from membership).
This document records the audit of the database-level seam and the
staged move to PostgreSQL row-level security as a second, independent
line of defence. **RLS is enforcing in production since the cutover on
27 December 2026**: the application (backend + workers) connects as the
non-owner `oraone_app` role (`LOGIN NOSUPERUSER NOBYPASSRLS`, password set
out-of-band, held only in the server root `.env.production` as
`APP_DB_PASSWORD`), migrations stay on the owner role, and
`backend/scripts/rls_cutover_check.py` passed against production plus a
rehearsal restore of the pre-cutover backup (88 tables ENABLE+FORCE with
policies, unstamped session reads zero tenant rows, wrong-tenant session
reads/updates zero rows). Product copy may now say RLS is enforced.

## Audit findings (19 December 2026)

1. **Table-owner / superuser bypass.** The application connects as
   `oraone_admin` (`docker-compose.prod.yml` builds `DATABASE_URL` from
   it), which Compose also creates as the PostgreSQL superuser
   (`POSTGRES_USER`) and which owns every table. A superuser bypasses
   RLS unconditionally; a table owner bypasses it unless `FORCE ROW
LEVEL SECURITY` is set. Policies without a role split would have
   been theatre.
2. **Non-fatal session stamp.** `apply_rls_on_session` caught every
   exception, logged `rls_session_stamp_failed`, and continued — a
   request could run tenant queries with no tenant pinned.
3. **Transaction-local stamp vs. mid-request commits.** The stamp used
   `set_config(..., true)` (transaction-local), while route handlers
   call `session.commit()` mid-request in ~249 places. The first commit
   silently dropped the tenant pin for the rest of the request.
4. **No policies at all.** No migration created a policy; the stamp was
   forward-compatibility only.
5. **Legitimate cross-tenant / pre-tenant paths exist** and must not be
   broken by a naive switch: identity bootstrap and org resolution
   (reads `users` / `organization_members` / `organizations` before any
   tenant can be pinned), platform-admin reads, public widget/session
   resolution by widget key, API-key auth, inbound webhooks, and
   background workers claiming jobs across organizations.

## Stage 0 — context plumbing (done)

`backend/app/database/rls.py`:

- `stamp_org_context` / `stamp_service_context` / `clear_rls_context`
  pin `app.org_id`, `app.user_id`, `app.bypass_rls` — always all three,
  so a re-stamp clears stale values.
- **Fail closed:** a stamp failure on PostgreSQL raises
  `RLSContextError`; `get_current_organization` and
  `get_platform_admin` turn it into HTTP 503 instead of serving
  unstamped. Stamping is skipped only on a known non-PostgreSQL
  dialect (SQLite unit tests), where `set_config` does not exist.
- **Survives commits:** the context is stored in `session.info` and an
  `after_begin` listener re-stamps it at the start of every new
  transaction on that session.
- **Explicit bypass:** platform-admin requests stamp
  `app.bypass_rls = 'on'` (with a greppable `reason=`) after the
  platform role is verified, instead of merely leaving the session
  unstamped. Policies treat unstamped as "no tenant" (zero rows).

## Stage 1 — role + core-table policies (done; was inert until the 27 December 2026 cutover)

Migration `0078_rls_stage01`:

- Creates role `oraone_app`: `NOLOGIN NOSUPERUSER NOCREATEDB
NOCREATEROLE NOREPLICATION NOBYPASSRLS`, not a table owner. No
  password is committed or generated; operations sets one out-of-band
  at cutover. Ordinary DML grants on tables/sequences (plus default
  privileges for future objects), revoked on `alembic_version`.
- `public.app_current_org_id()` returns the pinned tenant or NULL.
- `ENABLE ROW LEVEL SECURITY` (**not** `FORCE`) plus a
  `tenant_isolation` policy `FOR ALL TO oraone_app` on the core tenant
  tables: `projects`, `agents`, `knowledge_bases`, `documents`,
  `document_chunks`, `conversations`, `leads`, `websites`, `widgets`,
  `api_keys`, `integrations`, `webhook_endpoints`, `org_branding`,
  `visitor_profiles`. Predicate (both `USING` and `WITH CHECK`):
  explicit service bypass, or `organization_id =
app_current_org_id()`. Unstamped sessions match nothing.
- Because the app then still connected as owner/superuser, deploying this
  migration changed **no runtime behaviour** at the time. That was
  deliberate: it separated "policies exist and are reviewed" from
  "policies bite" (they bite since the 27 December 2026 cutover).
- Tables not covered by stage 1 (identity tables, org-less child
  tables, nullable-org tables) are covered by stage 2 below, except
  `document_chunks.organization_id` NULL legacy rows: invisible to
  `oraone_app` until backfilled — backfilled and set `NOT NULL` by
  migration `0088_chunks_org_not_null` (24 December 2026, cutover
  step 2 below), so no NULL-org chunks remain once that migration
  has run.

## Stage 2 — remaining tenant tables (done; was inert until the 27 December 2026 cutover)

Migration `0079_rls_stage2` extends the same fail-closed,
`ENABLE`-not-`FORCE`, `TO oraone_app` policies to every remaining
tenant-scoped table (64 tables; 78 of 87 ORM tables now carry a
policy):

- **49 direct tables** with non-null `organization_id` (workflows,
  billing subscriptions/invoices, collaboration, marketing,
  marketplace, sync, webhooks deliveries/outbox, widget
  sessions/events, website pages, crawl jobs/frontier, analytics,
  escalations, teams, entitlements, invitations, …): predicate
  identical to stage 1 — explicit service bypass, or
  `organization_id = app_current_org_id()`, for both `USING` and
  `WITH CHECK`.
- **Nullable-org tables** (`api_request_logs`, `audit_logs`,
  `billing_webhook_events`, `deployment_history`,
  `security_events`): same strict predicate, so NULL-org
  platform/system rows are visible only to the service context.
  `feature_flags` is the exception: NULL org means a global flag
  tenant code reads, so it has per-command policies — SELECT admits
  global rows to a _stamped_ session, INSERT/UPDATE/DELETE stay
  strict (a looser `FOR ALL` `USING` would have let a tenant DELETE
  global flags, since DELETE is governed by `USING` alone).
- **Org-less child tables** get join-based policies through their
  parent: `messages`→`conversations`, `agent_configs`→`agents`,
  `crawl_logs`→`crawl_jobs`, `team_members`→`teams`,
  `widget_domains`→`widgets`.
- **Identity tables**: `users` / `signup_consents` scoped to the
  pinned `app.user_id` (new `app_current_user_id()` helper),
  `organizations` to `app.org_id`, `organization_members` to either
  — always with the explicit service-bypass alternative.
  `get_current_organization` now stamps a reason-logged service
  context (`reason=org_resolution`) for the pre-tenant identity
  lookup and replaces it with the tenant context before any business
  query; a stamp failure is HTTP 503, never an unstamped lookup.

The nine tables stage 2 left uncovered (`plans`, `products`,
`admin_config_drafts`, `admin_config_overrides`,
`admin_config_publish_events`, `contact_submissions`,
`newsletter_subscribers`, `error_events`, `feature_flag_overrides`)
are not tenant-scoped; stage 3 prep below gives each its own
decision. Every ORM table's classification is pinned by
`backend/tests/test_rls_stage2.py` and
`backend/tests/test_rls_stage3_global.py`; a new table fails those
tests until it is classified.

## Stage 3 prep — global/platform policies (done; was inert until the 27 December 2026 cutover)

Migration `0080_rls_stage3_global` installs `ENABLE`-not-`FORCE`,
`TO oraone_app` policies on the nine remaining tables, so **every ORM
table (87/87) now carries a policy**:

- **Global catalogue** (`plans`, `products`): per-command policies —
  SELECT admits a stamped tenant/user session or the service context,
  INSERT/UPDATE/DELETE are service-only (same DELETE-governed-by-
  `USING` reasoning as `feature_flags` in stage 2). Unstamped
  sessions read nothing.
- **Service-only** (`admin_config_drafts`, `admin_config_overrides`,
  `admin_config_publish_events`, `error_events`,
  `contact_submissions`, `newsletter_subscribers`): every command
  requires the explicit service context. Contact/newsletter are
  deliberately **not** public-insert policies: the newsletter upsert
  (`INSERT ... ON CONFLICT DO UPDATE`) needs UPDATE rights on
  conflict, which cannot be granted publicly without letting any
  session rewrite subscriber rows. The public handlers stamp a
  reason-logged service context after validation at cutover instead.
- **Scope-aware read** (`feature_flag_overrides`): SELECT admits the
  service context or the pinned tenant's own
  `scope = 'organization'` rows (`scope_value` = pinned org id as
  text). Cohort-member rows are keyed by email hash, which no
  session GUC carries, so they stay service-only; writes are
  service-only.

This closes the old cutover step "decide the nine tables" and removes
the stage-1-grants write exposure on them once policies bite. It is
prep, not the cutover: no runtime behaviour changed while the app
still connected as owner/superuser (until 27 December 2026).

Tenant tables created after these stages carry the same fail-closed
policy in their own migration (`ENABLE` + `FORCE`, `TO PUBLIC`, direct
`organization_id` predicate) and name themselves in that migration's
`TENANT_TABLES`, which the classification tests check:
`booking_requests` (migration `0085_booking_requests`, 88 ORM tables).

## Stage 3 — cutover (done in production 27 December 2026)

In order, each step verified before the next:

1. Stamp explicit service/org context on every remaining path in
   finding 5 (workers per-job org pin where possible, service context
   only for claim/sweep queries; public widget and API-key resolution
   stamp the resolved org immediately after lookup; identity
   bootstrap, org creation and invite acceptance stamp service
   context for the pre-tenant writes, then the tenant context).
   Org resolution and platform admin (`get_platform_admin`) already
   stamp (stages 0/2). Done 20 December 2026: the context plumbing
   gained a user-only shape and `scoped_rls_context` (stamp + restore,
   so a scoped service stamp cannot leak bypass past its block);
   `platform_context` stamps service for its pre-tenant lookup then
   downgrades to user-only, `require_platform_role` re-stamps service
   once the role authorises cross-tenant access, `get_platform_admin`
   stamps service before its own lookup (it previously ran unstamped
   and would have 403'd every admin at cutover), and the public
   contact/newsletter handlers plus `error_events.persist_error_event`
   stamp reason-logged service context. The live proof
   `backend/tests/test_rls_live_pg.py` runs in CI against real
   PostgreSQL as `oraone_app`. Catalogue seeding
   (`billing_service.ensure_plans_seeded`,
   `entitlements._seed_missing_products`) and feature-flag resolution
   (`feature_flags._load_overrides`; cohort rows are service-only) now
   stamp reason-logged scoped service context and restore the caller's
   tenant pin (`backend/tests/test_rls_scoped_stamps.py`). Public
   widget and API-key resolution now stamp too: the public-key /
   key-prefix lookup runs in a reason-logged scoped service context
   (`public_widget_resolution` / `api_key_resolution`, restored or
   cleared on exit so bypass never lingers), then the resolved
   organization is stamped immediately — for API keys only after the
   secret and expiry verify, so a known prefix alone never pins a
   tenant; unknown keys and unverified secrets leave no context, and a
   stamp failure is HTTP 503, never an unstamped request
   (`widget_service.get_widget_by_key`,
   `api_key_service.authenticate`, same test file). Done 20 December
   2026 (later batch): workers, inbound webhooks and identity
   bootstrap are stamped too. Every background own-session site opens
   through `service_session(maker, reason=...)` (worker loops,
   workflow scheduler/runner/scheduling, webhook outbox, document
   processing, integration sync, website crawler, lead notification,
   identity account check) — a static test fails if a new unstamped
   own-session site appears. Where a job resolves one tenant it
   re-pins that organization before tenant work (workflow run load,
   outbox delivery, lead notification, workflow channel sender).
   Inbound omnichannel/voice webhooks resolve their binding in scoped
   service context and stamp the binding's organization only after
   per-binding authentication (voice: after signature verification);
   the Stripe webhook stamps service context only after signature
   verification. Identity bootstrap (email-code request/verify,
   dev-login, identity provisioning) stamps reason-logged service
   context with HTTP 503 on stamp failure; invite preview/acceptance
   run the token lookup in scoped service context, restore the
   caller's pin, and stamp the joined organization for audit/commit
   (`backend/tests/test_rls_worker_webhook_identity_stamps.py`).
2. ~~Backfill `document_chunks.organization_id` NULLs; add a
   `NOT NULL` migration if the column can be tightened.~~ Done
   24 December 2026 (migration `0088_chunks_org_not_null`):
   NULLs are backfilled from `documents` / `website_pages`, chunks
   with no reachable parent are deleted, and the column is
   `NOT NULL` in the migration and the ORM model. Both chunk
   creation sites already stamped the organization. Before upgrading
   a database that already holds chunks, run the migration's
   read-only `ORPHAN_REPORT_SQL` as a dry run and record how many
   NULL-organization chunks each parent would repair and how many
   orphans would be deleted.
3. Set the `oraone_app` password out-of-band, switch `DATABASE_URL`
   (not `ALEMBIC_DATABASE_URL`, which stays on the owner role) to
   `oraone_app`, and run the full backend suite + tenant-isolation
   HTTP tests against a real PostgreSQL as that role, including a
   direct proof that an unstamped session reads zero tenant rows and a
   wrong-tenant session cannot read or write another tenant's rows.
   Local proof done 25 December 2026: migrations to head
   (`0088_chunks_org_not_null`) on PostgreSQL 16, then the full backend
   suite connected as `oraone_app` (LOGIN enabled only for the local
   run, restored to `NOLOGIN` after; that proof run was 2477 passed,
   9 skipped, and the suite stands at 2479 passed, 9 skipped with the
   two fail-closed stamp tests added since). That run found and fixed the
   remaining unstamped paths: subject-keyed auth routes (profile,
   email change, account export/delete) now stamp the identity
   bootstrap service context, `get_current_project` stamps the
   tenant pin itself, and the Twilio call status callback stamps
   service context after signature verification. Test fixtures that seed or assert directly stamp
   service context, and org-dependency overrides stamp the tenant pin,
   mirroring production. Done in production 27 December 2026: password set
   out-of-band (`APP_DB_PASSWORD` in the server root `.env.production`),
   `DATABASE_URL` switched to `oraone_app` for backend + workers (host
   override first, then encoded in `docker-compose.prod.yml`),
   `rls_cutover_check.py` passed on a rehearsal restore of the pre-cutover
   backup and then against production, and tenant isolation proven with
   unstamped/correct-tenant/wrong-tenant counts (writes rolled back).
   Rollback remains: switch `DATABASE_URL` back to the owner role and
   restart backend + workers. Verify the switch (and rehearse it against a
   restored backup first) with the read-only, fail-closed
   `backend/scripts/rls_cutover_check.py`: it refuses unless the
   connection is `oraone_app` with `NOSUPERUSER NOBYPASSRLS`, every
   public table has ENABLE+FORCE RLS with a policy, and an unstamped
   session reads zero `organizations`/`projects` rows. Rollback is
   switching `DATABASE_URL` back to the owner role and restarting.
4. ~~Only then consider `FORCE ROW LEVEL SECURITY`~~ Done 20 December
   2026 (migration `0081_rls_force`, ahead of cutover): every
   `tenant_isolation*` policy was recreated `TO PUBLIC` with its
   command/`USING`/`WITH CHECK` preserved exactly, then `FORCE ROW
LEVEL SECURITY` was set on every policy table, so a non-superuser
   owner connection fails closed instead of bypassing. Runtime was
   unchanged at the time (the app then still connected as superuser,
   which bypasses RLS regardless; it connects as `oraone_app` since
   the 27 December 2026 cutover); Alembic stamps the service context for its own
   connection so data migrations as a non-superuser owner work
   deliberately. Proof: `backend/tests/test_rls_force.py` (static
   order/reversal pins) and the FORCE case in
   `backend/tests/test_rls_live_pg.py` (CI, real PostgreSQL: FORCE on
   - `TO PUBLIC` for every policy, and a scratch table owned by a
     fresh non-superuser role returning zero rows unstamped, only the
     pinned tenant stamped, wrong-tenant insert rejected). Product/security copy was updated to say RLS is enforced only after the
     27 December 2026 role switch was verified in production.

## Rollback

> Warning: each downgrade below is written for a database sitting at that
> stage's revision. From a later head (for example 0088) the same command
> also reverses every migration in between, including ones that drop
> tables. Check `alembic current` first and take a backup before any
> downgrade.

- FORCE migration: `alembic downgrade 0080_rls_stage3_global` removes
  `FORCE` and recreates the policies `TO oraone_app`, expressions
  preserved. Safe before cutover (superuser app connection unaffected
  either way).
- Stage 0 code: revert the commit; the old non-fatal stamp returns.
  No data impact.
- Stage 3 prep migration: `alembic downgrade 0079_rls_stage2` drops
  the nine global/platform policies and disables RLS on those tables;
  stage-1/2 objects are untouched. Safe at any point before cutover
  for the same reason as stage 2.
- Stage 2 migration: `alembic downgrade 0078_rls_stage01` drops the
  stage-2 policies, disables RLS on the stage-2 tables and drops
  `app_current_user_id()`; stage-1 objects are untouched. The
  org-resolution service stamp is harmless without the policies (it is
  replaced by the tenant stamp in the same request).
- Stage 1 migration: `alembic downgrade 0077_conversation_assigned_to`
  drops the policies, disables RLS on the core tables, drops
  `app_current_org_id()`, revokes the grants and drops `oraone_app`.
  Safe at any point before cutover because nothing connects as
  `oraone_app` yet. After cutover, first switch `DATABASE_URL` back to
  the owner role, then downgrade.
- The migration needs a role that can `CREATE ROLE` (the Compose
  superuser can). On a managed database without that privilege,
  pre-create `oraone_app` with the attributes above; the migration
  reuses and re-asserts them. Otherwise the upgrade fails loudly
  rather than silently skipping tenant isolation.
