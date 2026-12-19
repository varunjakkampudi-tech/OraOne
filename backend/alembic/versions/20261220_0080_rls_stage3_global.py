"""RLS stage 3 prep: policies on the global/platform tables.

Revision ID: 0080_rls_stage3_global
Revises: 0079_rls_stage2

Stages 1-2 (``0078_rls_stage01``, ``0079_rls_stage2``) installed the
non-owner ``oraone_app`` role and fail-closed ``tenant_isolation``
policies on every tenant-scoped table (78 of 87 ORM tables). The nine
tables left over are not tenant-scoped, so each needed its own
decision instead of the ``organization_id`` predicate. This migration
records those decisions as policies; with it, **every** ORM table
carries a policy. Shapes:

- **Global catalogue, stamped read** (``GLOBAL_READ_TABLES``:
  ``plans``, ``products``): SELECT admits a session stamped with a
  tenant or a user (the catalogue is read inside authenticated org
  requests) or the explicit service context; INSERT/UPDATE/DELETE are
  service-only, so a tenant session can never rewrite pricing or the
  product catalogue. Per-command policies, like ``feature_flags`` in
  stage 2: a looser ``FOR ALL`` ``USING`` would let a tenant DELETE
  catalogue rows, because DELETE is governed by ``USING`` alone. The
  lazy catalogue seeding in ``billing_service.ensure_plans_seeded`` /
  ``entitlements._seed_missing_products`` writes from tenant requests
  today, so at cutover it must run under a reason-logged service
  stamp (or be pre-seeded) — see the cutover checklist in
  ``docs/security/ROW-LEVEL-SECURITY.md``.
- **Service-only** (``SERVICE_ONLY_TABLES``: the three
  ``admin_config_*`` tables, ``error_events``, ``contact_submissions``,
  ``newsletter_subscribers``): every command requires the explicit
  ``app.bypass_rls = 'on'`` service context. Admin config and error
  events hold operator data (encrypted config values, stack traces)
  no tenant may read or write. Contact/newsletter rows are public
  submissions containing personal data: deliberately **not**
  public-insert (``WITH CHECK (true)``) policies — the newsletter
  upsert (``INSERT ... ON CONFLICT DO UPDATE``) needs UPDATE rights
  on conflict, which a public-insert-only policy cannot grant without
  also letting any session rewrite subscriber rows. Instead the
  public handlers stamp a reason-logged service context after
  validation at cutover, and reads stay platform-admin-only. The
  error-event writer opens a fresh unstamped session today; it too
  must stamp service context at cutover.
- **Scope-aware read** (``feature_flag_overrides``): SELECT admits
  the service context or the pinned tenant's own organisation-scope
  rows (``scope = 'organization'`` and ``scope_value`` equal to the
  pinned org id as text — the format ``feature_flags`` writes).
  Cohort-member rows are keyed by an email hash, which no session GUC
  carries, so they stay service-only: flag resolution reads them
  under a service stamp at cutover. Writes are service-only
  (super-admin flag administration).

Safety: ``ENABLE`` (not ``FORCE``) row level security, policies
``TO oraone_app`` only — exactly like stages 1-2. While the
application still connects as the owner/superuser role this migration
changes **no runtime behaviour**; the policies bite when
``DATABASE_URL`` switches to ``oraone_app`` at cutover. This is prep,
not the cutover: the remaining context-stamping paths, the
``document_chunks`` backfill and the role switch itself are listed in
``docs/security/ROW-LEVEL-SECURITY.md``. Requires stages 1-2 to have
run (the ``oraone_app`` role and the ``app_current_*_id()`` helpers);
without them this upgrade fails loudly rather than silently skipping
tenant isolation.

Downgrade drops every stage-3-prep policy and disables RLS on these
nine tables. Stage-1/2 objects (role, grants, tenant policies,
helpers) are untouched.
"""

from typing import NamedTuple, Optional, Sequence, Union

from alembic import op

revision: str = "0080_rls_stage3_global"
down_revision: Union[str, None] = "0079_rls_stage2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "oraone_app"
POLICY_NAME = "tenant_isolation"

_BYPASS = "current_setting('app.bypass_rls', true) = 'on'"
_CURRENT_ORG = "public.app_current_org_id()"
_CURRENT_USER = "public.app_current_user_id()"

# Global catalogue: readable by any stamped (tenant or user) session,
# writable only by the service context. Unstamped sessions read
# nothing — fail closed, never fail open.
GLOBAL_READ_TABLES: tuple[str, ...] = (
    "plans",
    "products",
)

# Operator / public-submission data: explicit service context only,
# for every command. No public-insert policy (see module docstring).
SERVICE_ONLY_TABLES: tuple[str, ...] = (
    "admin_config_drafts",
    "admin_config_overrides",
    "admin_config_publish_events",
    "contact_submissions",
    "error_events",
    "newsletter_subscribers",
)

# scope_value holds the organisation UUID as text for
# scope='organization' rows and an email hash for cohort rows; only
# the former can be matched against the pinned tenant.
SCOPE_AWARE_TABLE = "feature_flag_overrides"

_GLOBAL_READ_SELECT = (
    f"{_BYPASS} OR {_CURRENT_ORG} IS NOT NULL OR {_CURRENT_USER} IS NOT NULL"
)
_SCOPE_AWARE_SELECT = (
    f"{_BYPASS} OR (scope = 'organization' AND scope_value = {_CURRENT_ORG}::text)"
)


class Policy(NamedTuple):
    table: str
    name: str
    command: str  # ALL / SELECT / INSERT / UPDATE / DELETE
    using: Optional[str]  # None for INSERT (no USING clause)
    with_check: Optional[str]  # None for SELECT / DELETE


def _per_command(table: str, select_using: str) -> list[Policy]:
    """Stamped/scope-aware SELECT; every write service-only."""
    return [
        Policy(table, "tenant_isolation_select", "SELECT", select_using, None),
        Policy(table, "tenant_isolation_insert", "INSERT", None, _BYPASS),
        Policy(table, "tenant_isolation_update", "UPDATE", _BYPASS, _BYPASS),
        Policy(table, "tenant_isolation_delete", "DELETE", _BYPASS, None),
    ]


def policy_statements() -> tuple[Policy, ...]:
    """Every stage-3-prep policy, as data (exercised directly by tests)."""
    policies: list[Policy] = []
    for table in GLOBAL_READ_TABLES:
        policies.extend(_per_command(table, _GLOBAL_READ_SELECT))
    for table in SERVICE_ONLY_TABLES:
        policies.append(Policy(table, POLICY_NAME, "ALL", _BYPASS, _BYPASS))
    policies.extend(_per_command(SCOPE_AWARE_TABLE, _SCOPE_AWARE_SELECT))
    return tuple(policies)


def stage3_tables() -> tuple[str, ...]:
    """Unique tables this migration enables RLS on, in policy order."""
    seen: dict[str, None] = {}
    for policy in policy_statements():
        seen.setdefault(policy.table)
    return tuple(seen)


def upgrade() -> None:
    # Policies only (ENABLE, deliberately not FORCE; see docstring).
    # The role and helpers come from stages 1-2.
    for table in stage3_tables():
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    for policy in policy_statements():
        op.execute(f"DROP POLICY IF EXISTS {policy.name} ON public.{policy.table}")
        clauses = f"FOR {policy.command} TO {APP_ROLE}"
        if policy.using is not None:
            clauses += f" USING ({policy.using})"
        if policy.with_check is not None:
            clauses += f" WITH CHECK ({policy.with_check})"
        op.execute(f"CREATE POLICY {policy.name} ON public.{policy.table} {clauses}")


def downgrade() -> None:
    for policy in reversed(policy_statements()):
        op.execute(f"DROP POLICY IF EXISTS {policy.name} ON public.{policy.table}")
    for table in stage3_tables():
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
