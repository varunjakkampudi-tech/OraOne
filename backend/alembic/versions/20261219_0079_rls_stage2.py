"""RLS stage 2: policies on the remaining tenant-scoped tables.

Revision ID: 0079_rls_stage2
Revises: 0078_rls_stage01

Stage 1 (``0078_rls_stage01``) installed the non-owner ``oraone_app``
role and fail-closed ``tenant_isolation`` policies on 14 core tenant
tables. This stage extends the same treatment to every remaining
tenant-scoped table, in four shapes:

- **Direct** (``DIRECT_TENANT_TABLES``): non-null ``organization_id``;
  a row is visible/writable only for the session-pinned tenant
  (``app.org_id``, stamped fail-closed by ``app.database.rls``) or an
  explicit ``app.bypass_rls = 'on'`` service context. An unstamped
  session matches nothing — fail closed, never fail open. ``WITH
  CHECK`` mirrors ``USING`` so a tenant cannot insert or move rows
  into another tenant.
- **Nullable-org** (``NULLABLE_ORG_TABLES``): same predicate; NULL-org
  rows (platform/system records in audit, security, API-request and
  billing-webhook logs, deployment history) are visible only to the
  service context, never to a tenant. ``feature_flags`` is the one
  exception: a NULL org there means a global flag that tenant code
  legitimately reads (entitlements / ops flag evaluation), so it gets
  per-command policies — SELECT admits global rows to a *stamped*
  tenant (or service) session, while INSERT/UPDATE/DELETE stay
  strict, so a tenant can neither create, modify nor delete a global
  flag. (A single ``FOR ALL`` policy with a looser ``USING`` would
  have let a tenant DELETE global rows, because DELETE is governed
  by ``USING`` alone.)
- **Child tables without their own ``organization_id``**
  (``CHILD_TABLE_POLICIES``): join-based predicate through the parent
  row (``messages`` → ``conversations``, ``agent_configs`` →
  ``agents``, ``crawl_logs`` → ``crawl_jobs``, ``team_members`` →
  ``teams``, ``widget_domains`` → ``widgets``). The parent's own
  policy applies inside the subquery too, which is consistent: the
  parent is visible exactly when it belongs to the pinned tenant.
- **Identity tables** (``IDENTITY_TABLE_POLICIES``): ``users`` and
  ``signup_consents`` are scoped to the pinned ``app.user_id``,
  ``organizations`` to the pinned ``app.org_id``, and
  ``organization_members`` to either. These are read *before* a
  tenant can be pinned (identity bootstrap / org resolution), so at
  cutover those paths must stamp an explicit, reason-logged service
  context for the lookup and then the resolved tenant context —
  ``get_current_organization`` already does this; the remaining
  pre-tenant paths are listed in
  ``docs/security/ROW-LEVEL-SECURITY.md``.

Deliberately not covered here (not tenant-scoped; see the doc):
platform/global tables ``plans``, ``products``,
``admin_config_drafts``, ``admin_config_overrides``,
``admin_config_publish_events``, ``contact_submissions``,
``newsletter_subscribers``, ``error_events`` and
``feature_flag_overrides``. They need a global-read / service-only /
public-insert policy decision per table at cutover; until then the
``oraone_app`` DML grants from stage 1 would let a tenant session
write them, which is why the cutover checklist gates on it. The
classification of every ORM table is pinned by
``backend/tests/test_rls_stage2.py`` so a new table cannot silently
land unclassified.

Safety: ``ENABLE`` (not ``FORCE``) row level security, policies
``TO oraone_app`` only — exactly like stage 1. While the application
still connects as the owner/superuser role this migration changes
**no runtime behaviour**; the policies bite when ``DATABASE_URL``
switches to ``oraone_app`` at the cutover stage. Requires stage 1 to
have run (the ``oraone_app`` role and ``app_current_org_id()``);
without them this upgrade fails loudly rather than silently skipping
tenant isolation.

Downgrade drops every stage-2 policy, disables RLS on the stage-2
tables and drops ``app_current_user_id()``. Stage-1 objects (role,
grants, core policies, ``app_current_org_id()``) are untouched.
"""

from typing import NamedTuple, Optional, Sequence, Union

from alembic import op

revision: str = "0079_rls_stage2"
down_revision: Union[str, None] = "0078_rls_stage01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "oraone_app"
POLICY_NAME = "tenant_isolation"

_BYPASS = "current_setting('app.bypass_rls', true) = 'on'"
_CURRENT_ORG = "public.app_current_org_id()"
_CURRENT_USER = "public.app_current_user_id()"

# Fail-closed direct predicate shared by USING and WITH CHECK:
# app_current_org_id() is NULL when no tenant is pinned, and
# ``organization_id = NULL`` is never true.
_DIRECT_PREDICATE = f"{_BYPASS} OR organization_id = {_CURRENT_ORG}"

# Remaining tables with a non-null organization_id (organization_members
# is in IDENTITY_TABLE_POLICIES below). Kept in sync with the ORM by
# backend/tests/test_rls_stage2.py.
DIRECT_TENANT_TABLES: tuple[str, ...] = (
    "activity_feed",
    "agent_channels",
    "agent_prompt_versions",
    "ai_model_policies",
    "analytics_events",
    "answer_feedback",
    "call_attempts",
    "call_campaigns",
    "channel_inbound_receipts",
    "comments",
    "conversation_folders",
    "cost_reports",
    "crawl_frontier",
    "crawl_jobs",
    "daily_metrics",
    "do_not_contact",
    "document_versions",
    "escalations",
    "feature_requests",
    "integration_documents",
    "invoices",
    "knowledge_folders",
    "marketing_campaigns",
    "marketing_recipients",
    "marketplace_installations",
    "marketplace_reviews",
    "mentions",
    "notifications",
    "organization_entitlements",
    "organization_invitations",
    "reactions",
    "resource_follows",
    "resource_permissions",
    "subscriptions",
    "sync_jobs",
    "sync_logs",
    "tasks",
    "teams",
    "usage_counters",
    "webhook_deliveries",
    "webhook_outbox",
    "website_pages",
    "widget_events",
    "widget_sessions",
    "workflow_run_steps",
    "workflow_runs",
    "workflow_steps",
    "workflow_versions",
    "workflows",
)

# Nullable organization_id, strict predicate: NULL-org rows are
# platform/system records, visible only to the service context.
NULLABLE_ORG_TABLES: tuple[str, ...] = (
    "api_request_logs",
    "audit_logs",
    "billing_webhook_events",
    "deployment_history",
    "security_events",
)

# feature_flags: NULL org == global flag, readable by a stamped tenant
# session, writable only by the service context (per-command policies
# below; see module docstring for why FOR ALL would be wrong).
GLOBAL_READ_TABLE = "feature_flags"

# Child tables with no organization_id of their own:
# table -> (foreign-key column, parent table with organization_id).
CHILD_TABLE_POLICIES: dict[str, tuple[str, str]] = {
    "agent_configs": ("agent_id", "agents"),
    "crawl_logs": ("job_id", "crawl_jobs"),
    "messages": ("conversation_id", "conversations"),
    "team_members": ("team_id", "teams"),
    "widget_domains": ("widget_id", "widgets"),
}

# Identity tables: table -> predicate (used for USING and WITH CHECK).
IDENTITY_TABLE_POLICIES: dict[str, str] = {
    "users": f"{_BYPASS} OR id = {_CURRENT_USER}",
    "organizations": f"{_BYPASS} OR id = {_CURRENT_ORG}",
    "organization_members": (
        f"{_BYPASS} OR organization_id = {_CURRENT_ORG} OR user_id = {_CURRENT_USER}"
    ),
    "signup_consents": f"{_BYPASS} OR user_id = {_CURRENT_USER}",
}


class Policy(NamedTuple):
    table: str
    name: str
    command: str  # ALL / SELECT / INSERT / UPDATE / DELETE
    using: Optional[str]  # None for INSERT (no USING clause)
    with_check: Optional[str]  # None for SELECT / DELETE


def _child_predicate(table: str, fk_column: str, parent: str) -> str:
    return (
        f"{_BYPASS} OR EXISTS ("
        f"SELECT 1 FROM public.{parent} AS parent_row "
        f"WHERE parent_row.id = {table}.{fk_column} "
        f"AND parent_row.organization_id = {_CURRENT_ORG})"
    )


def policy_statements() -> tuple[Policy, ...]:
    """Every stage-2 policy, as data (exercised directly by tests)."""
    policies: list[Policy] = []
    for table in DIRECT_TENANT_TABLES + NULLABLE_ORG_TABLES:
        policies.append(
            Policy(table, POLICY_NAME, "ALL", _DIRECT_PREDICATE, _DIRECT_PREDICATE)
        )
    # feature_flags: global (NULL-org) rows readable by a stamped
    # session; writes strict. Unstamped sessions read nothing.
    policies.extend(
        [
            Policy(
                GLOBAL_READ_TABLE,
                "tenant_isolation_select",
                "SELECT",
                f"{_BYPASS} OR ({_CURRENT_ORG} IS NOT NULL AND "
                f"(organization_id IS NULL OR organization_id = {_CURRENT_ORG}))",
                None,
            ),
            Policy(
                GLOBAL_READ_TABLE,
                "tenant_isolation_insert",
                "INSERT",
                None,
                _DIRECT_PREDICATE,
            ),
            Policy(
                GLOBAL_READ_TABLE,
                "tenant_isolation_update",
                "UPDATE",
                _DIRECT_PREDICATE,
                _DIRECT_PREDICATE,
            ),
            Policy(
                GLOBAL_READ_TABLE,
                "tenant_isolation_delete",
                "DELETE",
                _DIRECT_PREDICATE,
                None,
            ),
        ]
    )
    for table, (fk_column, parent) in CHILD_TABLE_POLICIES.items():
        predicate = _child_predicate(table, fk_column, parent)
        policies.append(Policy(table, POLICY_NAME, "ALL", predicate, predicate))
    for table, predicate in IDENTITY_TABLE_POLICIES.items():
        policies.append(Policy(table, POLICY_NAME, "ALL", predicate, predicate))
    return tuple(policies)


def stage2_tables() -> tuple[str, ...]:
    """Unique tables this migration enables RLS on, in policy order."""
    seen: dict[str, None] = {}
    for policy in policy_statements():
        seen.setdefault(policy.table)
    return tuple(seen)


def upgrade() -> None:
    # --- helper: the pinned user, NULL when unstamped (fail closed) ---
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_current_user_id()
        RETURNS uuid
        LANGUAGE sql
        STABLE
        AS $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION public.app_current_user_id() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION public.app_current_user_id() TO {APP_ROLE}")

    # --- policies (ENABLE, deliberately not FORCE; see docstring) ---
    for table in stage2_tables():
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
    for table in stage2_tables():
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS public.app_current_user_id()")
