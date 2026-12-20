"""RLS FORCE: subject the table owner to the tenant policies too.

Revision ID: 0081_rls_force
Revises: 0080_rls_stage3_global

Stages 1-3 prep (``0078``-``0080``) installed fail-closed
``tenant_isolation*`` policies on every ORM table (87/87), but as
``ENABLE`` (not ``FORCE``) row level security with policies
``TO oraone_app`` only. That left one hole: a connection as the
(non-superuser) table owner bypasses RLS entirely, so a future
owner-role connection used for tenant queries would silently skip
tenant isolation.

This migration closes it in two steps, in order:

1. Recreate every ``tenant_isolation*`` policy ``TO PUBLIC``,
   preserving its command, ``USING`` and ``WITH CHECK`` expressions
   exactly as installed (read back from ``pg_policies``). Widening the
   policy audience grants nothing by itself -- table privileges still
   belong only to the owner and ``oraone_app`` -- but it means the
   same fail-closed predicate now governs whichever role connects.
   Without this step, ``FORCE`` would default-deny the owner (no
   policy matches it), breaking legitimate owner access instead of
   scoping it.
2. ``FORCE ROW LEVEL SECURITY`` on every table that carries a
   ``tenant_isolation*`` policy, so the owner is subject to step 1.

Runtime behaviour today is unchanged: the application still connects
as the Compose superuser (superusers bypass RLS unconditionally,
FORCE or not) until the cutover switches ``DATABASE_URL`` to
``oraone_app``. What changes is the failure mode of a mistake: an
owner-role tenant connection now fails closed (unstamped = zero
rows) instead of failing open. Alembic stamps the explicit service
context for its own connection (``backend/alembic/env.py``), so data
migrations run as a non-superuser owner keep working deliberately,
not by bypass.

Downgrade reverses both steps: ``NO FORCE`` first, then policies
recreated ``TO oraone_app`` with their expressions preserved.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0081_rls_force"
down_revision: Union[str, None] = "0080_rls_stage3_global"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "oraone_app"

# Recreate every tenant_isolation* policy for a new audience, keeping
# command/USING/WITH CHECK byte-for-byte as PostgreSQL stored them.
# Fails loudly if stages 1-3 prep did not run: silently forcing RLS
# with no policies would default-deny everyone.
_RECREATE_POLICIES = """
DO $$
DECLARE
    p record;
    stmt text;
    seen integer := 0;
BEGIN
    FOR p IN
        SELECT tablename, policyname, cmd, qual, with_check
        FROM pg_policies
        WHERE schemaname = 'public'
          AND policyname LIKE 'tenant\\_isolation%'
    LOOP
        seen := seen + 1;
        stmt := format(
            'CREATE POLICY %I ON public.%I FOR %s TO {audience}',
            p.policyname, p.tablename, p.cmd
        );
        IF p.qual IS NOT NULL THEN
            stmt := stmt || format(' USING (%s)', p.qual);
        END IF;
        IF p.with_check IS NOT NULL THEN
            stmt := stmt || format(' WITH CHECK (%s)', p.with_check);
        END IF;
        EXECUTE format('DROP POLICY %I ON public.%I', p.policyname, p.tablename);
        EXECUTE stmt;
    END LOOP;
    IF seen = 0 THEN
        RAISE EXCEPTION 'no tenant_isolation policies found; run 0078-0080 first';
    END IF;
END
$$
"""

_FORCE_TABLES = """
DO $$
DECLARE
    t record;
BEGIN
    FOR t IN
        SELECT DISTINCT tablename
        FROM pg_policies
        WHERE schemaname = 'public'
          AND policyname LIKE 'tenant\\_isolation%'
    LOOP
        EXECUTE format(
            'ALTER TABLE public.%I {verb} ROW LEVEL SECURITY', t.tablename
        );
    END LOOP;
END
$$
"""


_HELPER_FUNCTIONS = ("app_current_org_id", "app_current_user_id")


def upgrade() -> None:
    # The policy predicates call these helpers; with policies widened
    # TO PUBLIC every role subject to them needs EXECUTE (0078 granted
    # it to oraone_app only, which made owner queries error instead of
    # failing closed).
    for fn in _HELPER_FUNCTIONS:
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn}() TO PUBLIC")
    # Audience first (owner gets the predicate), then FORCE (owner is
    # subject to it). The reverse order would default-deny the owner
    # for the duration of the migration transaction.
    op.execute(_RECREATE_POLICIES.format(audience="PUBLIC"))
    op.execute(_FORCE_TABLES.format(verb="FORCE"))


def downgrade() -> None:
    op.execute(_FORCE_TABLES.format(verb="NO FORCE"))
    op.execute(_RECREATE_POLICIES.format(audience=APP_ROLE))
    for fn in _HELPER_FUNCTIONS:
        op.execute(f"REVOKE ALL ON FUNCTION public.{fn}() FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION public.{fn}() TO {APP_ROLE}")
