# PostgreSQL row-level security (RLS) — staged plan

Tenant isolation is enforced today by application queries
(`organization_id` filters, org resolved server-side from membership).
This document records the audit of the database-level seam and the
staged move to PostgreSQL row-level security as a second, independent
line of defence. **RLS is not yet enforcing anything in production**:
stages 0–3 prep below are installed but inert until the cutover stage
switches the application to the non-owner role. Do not claim otherwise
in product copy.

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

## Stage 1 — role + core-table policies (done, inert until cutover)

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
- Because the app still connects as owner/superuser, deploying this
  migration changes **no runtime behaviour**. That is deliberate: it
  separates "policies exist and are reviewed" from "policies bite".
- Tables not covered by stage 1 (identity tables, org-less child
  tables, nullable-org tables) are covered by stage 2 below, except
  ``document_chunks.organization_id`` NULL legacy rows: invisible to
  ``oraone_app`` until backfilled — backfill before cutover.

## Stage 2 — remaining tenant tables (done, inert until cutover)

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
  global rows to a *stamped* session, INSERT/UPDATE/DELETE stay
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

## Stage 3 prep — global/platform policies (done, inert until cutover)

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
prep, not the cutover: no runtime behaviour changes while the app
connects as owner/superuser.

## Stage 3 — cutover (not done; deployment gate)

In order, each step verified before the next:

1. Stamp explicit service/org context on every remaining path in
   finding 5 (workers per-job org pin where possible, service context
   only for claim/sweep queries; public widget and API-key resolution
   stamp the resolved org immediately after lookup; identity
   bootstrap, org creation and invite acceptance stamp service
   context for the pre-tenant writes, then the tenant context).
   Org resolution and platform admin (`get_platform_admin`) already
   stamp (stages 0/2). Known unstamped paths audited 20 December
   2026, each needing a reason-logged stamp before the role switch:
   - `app/middleware/platform_context.py`
     (`get_current_platform_context` / `require_platform_role`) does
     not stamp at all, yet gates `admin_analytics`, `admin_config`,
     `admin_logs`, `feature_flags` (user flag read + super-admin
     writes) and `rbac` routes — including its own pre-tenant
     `users` lookup. It needs the same service-stamp treatment as
     org resolution (service for the lookup; service retained only
     where the platform role authorises cross-tenant access).
   - Public `POST /api/contact` and `POST /api/newsletter` handlers
     (service stamp after Turnstile/validation; reads are already
     platform-admin-only).
   - `error_events.persist_error_event` opens a fresh unstamped
     session per failure (service stamp, reason-logged).
   - Lazy catalogue seeding from tenant requests
     (`billing_service.ensure_plans_seeded`,
     `entitlements._seed_missing_products`) writes `plans`/`products`,
     which are service-write-only under stage 3 prep — pre-seed at
     deploy time or stamp service context for the seed.
   - Feature-flag resolution (`enabled_flag_keys`) reads cohort
     overrides, which are service-only; it runs under the unstamped
     platform context today.
2. Backfill `document_chunks.organization_id` NULLs; add a
   `NOT NULL` migration if the column can be tightened.
3. Set the `oraone_app` password out-of-band, switch `DATABASE_URL`
   (not `ALEMBIC_DATABASE_URL`, which stays on the owner role) to
   `oraone_app`, and run the full backend suite + tenant-isolation
   HTTP tests against a real PostgreSQL as that role, including a
   direct proof that an unstamped session reads zero tenant rows and a
   wrong-tenant session cannot read or write another tenant's rows.
4. Only then consider `FORCE ROW LEVEL SECURITY` (protects against a
   future owner-role connection being used for tenant queries) and
   update product/security copy to say RLS is enforced.

## Rollback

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
