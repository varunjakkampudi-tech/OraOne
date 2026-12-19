"""RLS stage 0+1: non-owner app role + policies on core tenant tables.

Revision ID: 0078_rls_stage01
Revises: 0077_conversation_assigned_to

Why this shape (full audit + cutover plan:
``docs/security/ROW-LEVEL-SECURITY.md``):

- The application currently connects as ``oraone_admin``, which Compose
  creates as the PostgreSQL superuser and which owns every table. A
  superuser bypasses row-level security unconditionally, and a table
  owner bypasses it unless ``FORCE`` is set — so policies alone would
  change nothing today, and ``FORCE`` alone would still change nothing
  while the app connects as superuser.
- This migration therefore creates the non-owner, non-superuser,
  ``NOBYPASSRLS`` role ``oraone_app`` (``NOLOGIN``: no password is
  committed or generated here; operations sets one out-of-band at
  cutover), grants it ordinary DML, and installs fail-closed tenant
  policies on the core tenant tables below.
- ``ENABLE`` (not ``FORCE``) row level security: while the app still
  connects as the owner/superuser there is **zero behaviour change**,
  which makes this migration safe to deploy ahead of the cutover. The
  policies bite the moment ``DATABASE_URL`` switches to ``oraone_app``.
  ``FORCE`` is deliberately left to the cutover stage, after every
  cross-tenant path (workers, public widget, webhooks, identity
  bootstrap) stamps an explicit service context — forcing it now would
  break those paths for any non-owner connection without adding
  protection while the app role is still the owner.
- Policy predicate: a row is visible/writable only when its
  ``organization_id`` equals the session-pinned ``app.org_id`` (stamped
  fail-closed by ``app.database.rls``), or the session carries the
  explicit ``app.bypass_rls = 'on'`` service context. An unstamped
  session matches nothing (``NULLIF(current_setting(...), '')`` is
  NULL, and ``organization_id = NULL`` is never true) — fail closed,
  never fail open. ``WITH CHECK`` mirrors ``USING`` so a tenant cannot
  insert or move rows into another tenant.
- Identity tables (``users``, ``organizations``,
  ``organization_members``) are intentionally excluded: org resolution
  reads them *before* any tenant can be pinned. They need a pre-auth
  user-scoped policy design in a later stage. Tables without their own
  ``organization_id`` (``messages``, ``agent_configs``, ``crawl_logs``,
  ``team_members``, ``widget_domains``, ...) likewise wait for
  join-based policies.

Requires a migration role that can ``CREATE ROLE`` (the Compose
``oraone_admin`` superuser can). On a managed database without that
privilege, pre-create ``oraone_app`` with the attributes below and this
migration will reuse it; otherwise the upgrade fails loudly rather than
silently skipping tenant isolation.

Downgrade drops the policies, disables RLS on the core tables, drops
the helper functions, revokes the grants and drops the role.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0078_rls_stage01"
down_revision: Union[str, None] = "0077_conversation_assigned_to"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "oraone_app"
POLICY_NAME = "tenant_isolation"

# Core tenant tables: direct, non-null ``organization_id`` (except
# ``document_chunks``, whose column is nullable for legacy rows — NULL-org
# chunks are invisible to the app role until backfilled, which is the
# fail-closed direction). Kept in sync with the ORM by
# ``backend/tests/test_rls_stage01.py``.
CORE_TENANT_TABLES: tuple[str, ...] = (
    "projects",
    "agents",
    "knowledge_bases",
    "documents",
    "document_chunks",
    "conversations",
    "leads",
    "websites",
    "widgets",
    "api_keys",
    "integrations",
    "webhook_endpoints",
    "org_branding",
    "visitor_profiles",
)

# Fail-closed predicate shared by USING and WITH CHECK.
# ``app_current_org_id()`` is NULL when no tenant is pinned, and
# ``organization_id = NULL`` is never true, so an unstamped session
# sees and writes nothing.
_PREDICATE = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR organization_id = public.app_current_org_id()"
)


def upgrade() -> None:
    # --- non-owner application role (no password, cannot log in yet) ---
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE}
                    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                    NOREPLICATION NOBYPASSRLS;
            END IF;
        END
        $$
        """
    )
    # Re-assert the safety attributes even if the role was pre-created
    # by operations with looser settings.
    op.execute(
        f"ALTER ROLE {APP_ROLE} NOSUPERUSER NOCREATEDB NOCREATEROLE "
        "NOREPLICATION NOBYPASSRLS"
    )

    # --- ordinary DML for the app role, nothing more ---
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE "
        f"ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"
    )
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    # Future tables/sequences created by the migration role get the same
    # DML grants automatically; RLS policies for new tenant tables must
    # still be added by their own migration.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
    )
    # The app role has no business touching migration bookkeeping.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF to_regclass('public.alembic_version') IS NOT NULL THEN
                REVOKE ALL ON TABLE public.alembic_version FROM {APP_ROLE};
            END IF;
        END
        $$
        """
    )

    # --- helper: the pinned tenant, NULL when unstamped (fail closed) ---
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_current_org_id()
        RETURNS uuid
        LANGUAGE sql
        STABLE
        AS $$ SELECT NULLIF(current_setting('app.org_id', true), '')::uuid $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION public.app_current_org_id() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION public.app_current_org_id() TO {APP_ROLE}")

    # --- policies on core tenant tables (ENABLE, deliberately not FORCE) ---
    for table in CORE_TENANT_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS {POLICY_NAME} ON public.{table}")
        op.execute(
            f"CREATE POLICY {POLICY_NAME} ON public.{table} "
            f"FOR ALL TO {APP_ROLE} "
            f"USING ({_PREDICATE}) WITH CHECK ({_PREDICATE})"
        )


def downgrade() -> None:
    for table in CORE_TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {POLICY_NAME} ON public.{table}")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS public.app_current_org_id()")
    # Revoke everything granted above, then drop the role. Guarded so a
    # partially-applied upgrade can still be rolled back.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                EXECUTE 'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                    || 'REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES '
                    || 'FROM {APP_ROLE}';
                EXECUTE 'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                    || 'REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE}';
                EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA public '
                    || 'FROM {APP_ROLE}';
                EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public '
                    || 'FROM {APP_ROLE}';
                EXECUTE 'REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}';
                EXECUTE 'DROP ROLE {APP_ROLE}';
            END IF;
        END
        $$
        """
    )
