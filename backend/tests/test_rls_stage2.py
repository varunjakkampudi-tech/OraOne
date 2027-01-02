"""RLS stage 2 — policies on the remaining tenant-scoped tables.

No live PostgreSQL in this suite (same contract style as
``test_rls_stage01.py``): migration ``0079_rls_stage2`` is checked as
data — every ORM table is classified exactly once (stage-1 core,
stage-2 tenant, or explicitly global/platform), every policy
predicate is fail-closed with an explicit service-context bypass,
join-based child policies match the real foreign keys, and the
``feature_flags`` global-read split cannot be used to write or delete
global rows. The org-resolution service stamp that identity-table
policies require is exercised against a fake session.

Live enforcement (connecting as ``oraone_app`` and proving cross-tenant
reads return zero rows) remains a cutover-stage gate; see
``docs/security/ROW-LEVEL-SECURITY.md``.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
STAGE1_PATH = VERSIONS / "20261219_0078_rls_stage01.py"
STAGE2_PATH = VERSIONS / "20261219_0079_rls_stage2.py"
# Tenant tables created after the RLS stages carry the same policy in
# their own migration; each such migration names them in TENANT_TABLES.
LATER_TENANT_MIGRATIONS = (
    VERSIONS / "20261223_0085_booking_requests.py",
    VERSIONS / "20261228_0089_inbound_call_usage.py",
    VERSIONS / "20270102_0102_ai_auxiliary_calls.py",
)
# Global/platform tables created after the RLS stages carry their
# service-only policy in their own migration; each such migration names
# them in GLOBAL_TABLES.
LATER_GLOBAL_MIGRATIONS = (
    VERSIONS / "20261228_0090_backup_status_records.py",
    VERSIONS / "20261228_0091_request_hourly_buckets.py",
    VERSIONS / "20261228_0092_worker_heartbeats.py",
    VERSIONS / "20261229_0094_operational_alerts.py",
    VERSIONS / "20261231_0099_data_subject_requests.py",
    VERSIONS / "20261231_0100_support_ticket_replies.py",
    VERSIONS / "20270101_0101_retention_prune_runs.py",
)

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
USER = uuid.UUID("22222222-2222-2222-2222-222222222222")

# Not tenant-scoped: platform/global tables that need a global-read /
# service-only / public-insert decision at cutover (see migration
# docstring). Listing them here is the point: a new table that is in
# none of the three sets fails the classification test below instead
# of silently landing without a policy decision.
GLOBAL_PLATFORM_TABLES = {
    "admin_config_drafts",
    "admin_config_overrides",
    "admin_config_publish_events",
    "contact_submissions",
    "error_events",
    "feature_flag_overrides",
    "newsletter_subscribers",
    "plans",
    "products",
}


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _all_orm_tables() -> dict:
    """Every ORM table, including model modules the package __init__
    does not import (admin_config_override, feature_flag_override)."""
    import app.database.models as models_pkg

    for info in pkgutil.iter_modules(models_pkg.__path__):
        importlib.import_module(f"app.database.models.{info.name}")
    from app.database.base import Base

    return Base.metadata.tables


def test_migration_revision_chain():
    migration = _load(STAGE2_PATH, "rls_stage2")
    assert migration.revision == "0079_rls_stage2"
    assert migration.down_revision == "0078_rls_stage01"


def test_every_orm_table_is_classified_exactly_once():
    """Drift guard: no table may silently lack an RLS decision."""
    stage1 = _load(STAGE1_PATH, "rls_stage01")
    stage2 = _load(STAGE2_PATH, "rls_stage2")
    core = set(stage1.CORE_TENANT_TABLES)
    tenant = set(stage2.stage2_tables())
    later: set[str] = set()
    for path in LATER_TENANT_MIGRATIONS:
        later |= set(_load(path, path.stem).TENANT_TABLES)
    later_global: set[str] = set()
    for path in LATER_GLOBAL_MIGRATIONS:
        later_global |= set(_load(path, path.stem).GLOBAL_TABLES)
    assert not (core & tenant), "stage 2 must not re-policy stage-1 tables"
    assert not (core & GLOBAL_PLATFORM_TABLES)
    assert not (tenant & GLOBAL_PLATFORM_TABLES)
    assert not (later & (core | tenant | GLOBAL_PLATFORM_TABLES))
    assert not (later_global & (core | tenant | later | GLOBAL_PLATFORM_TABLES))
    assert core | tenant | later | later_global | GLOBAL_PLATFORM_TABLES == set(
        _all_orm_tables()
    )


def test_direct_and_nullable_tables_match_orm_org_column():
    migration = _load(STAGE2_PATH, "rls_stage2")
    tables = _all_orm_tables()
    assert len(migration.DIRECT_TENANT_TABLES) == 49
    for name in migration.DIRECT_TENANT_TABLES:
        org = tables[name].columns["organization_id"]
        assert not org.nullable, f"{name}.organization_id should be NOT NULL"
    for name in migration.NULLABLE_ORG_TABLES + (migration.GLOBAL_READ_TABLE,):
        org = tables[name].columns["organization_id"]
        assert org.nullable, f"{name}.organization_id should be nullable"


def test_child_policies_match_real_foreign_keys():
    migration = _load(STAGE2_PATH, "rls_stage2")
    tables = _all_orm_tables()
    assert set(migration.CHILD_TABLE_POLICIES) == {
        "agent_configs",
        "crawl_logs",
        "messages",
        "team_members",
        "widget_domains",
    }
    for table, (fk_column, parent) in migration.CHILD_TABLE_POLICIES.items():
        assert "organization_id" not in tables[table].columns
        targets = {
            fk.target_fullname for fk in tables[table].columns[fk_column].foreign_keys
        }
        assert targets == {f"{parent}.id"}, f"{table}.{fk_column} -> {targets}"
        assert not tables[parent].columns["organization_id"].nullable


def test_identity_policies_scope_to_pinned_user_or_org():
    migration = _load(STAGE2_PATH, "rls_stage2")
    tables = _all_orm_tables()
    policies = {p.table: p for p in migration.policy_statements()}
    assert set(migration.IDENTITY_TABLE_POLICIES) == {
        "users",
        "organizations",
        "organization_members",
        "signup_consents",
    }
    assert "id = public.app_current_user_id()" in policies["users"].using
    assert "id = public.app_current_org_id()" in policies["organizations"].using
    members = policies["organization_members"].using
    assert "organization_id = public.app_current_org_id()" in members
    assert "user_id = public.app_current_user_id()" in members
    assert "user_id = public.app_current_user_id()" in policies["signup_consents"].using
    for table in migration.IDENTITY_TABLE_POLICIES:
        assert policies[table].using == policies[table].with_check
    assert "user_id" in tables["signup_consents"].columns


def test_every_policy_is_fail_closed_with_explicit_service_bypass():
    migration = _load(STAGE2_PATH, "rls_stage2")
    for policy in migration.policy_statements():
        for predicate in (policy.using, policy.with_check):
            if predicate is None:
                continue
            # Only two ways in: explicit service context, or the pinned
            # tenant/user. Unstamped (NULL helpers) matches nothing.
            assert "current_setting('app.bypass_rls', true) = 'on'" in predicate
            assert (
                "app_current_org_id()" in predicate
                or "app_current_user_id()" in predicate
            )
            assert "OR true" not in predicate.lower()
            assert "IS NULL" not in predicate or policy.name.endswith("_select"), (
                f"{policy.table}/{policy.name} must not admit NULL-org rows"
            )
        if policy.command == "ALL":
            assert policy.using == policy.with_check


def test_feature_flags_global_read_cannot_write_or_delete_global_rows():
    """NULL-org flags are global: readable stamped, never tenant-writable.

    DELETE is governed by USING alone, so the global-read allowance
    must live in a SELECT-only policy — a looser FOR ALL USING would
    let any tenant delete global flags.
    """
    migration = _load(STAGE2_PATH, "rls_stage2")
    flag_policies = [
        p for p in migration.policy_statements() if p.table == "feature_flags"
    ]
    assert {p.command for p in flag_policies} == {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
    }
    by_command = {p.command: p for p in flag_policies}
    select = by_command["SELECT"].using
    assert "organization_id IS NULL" in select
    assert "app_current_org_id() IS NOT NULL" in select  # stamped only
    for command in ("INSERT", "UPDATE", "DELETE"):
        policy = by_command[command]
        for predicate in (policy.using, policy.with_check):
            if predicate is not None:
                assert "IS NULL" not in predicate


def _capture_sql(migration, func_name: str) -> list[str]:
    executed: list[str] = []
    original = migration.op
    migration.op = SimpleNamespace(execute=executed.append)
    try:
        getattr(migration, func_name)()
    finally:
        migration.op = original
    return executed


def test_upgrade_sql_enables_not_forces_and_targets_app_role():
    migration = _load(STAGE2_PATH, "rls_stage2")
    sql = _capture_sql(migration, "upgrade")
    joined = "\n".join(sql)
    assert "FORCE ROW LEVEL SECURITY" not in joined
    assert "PASSWORD" not in joined.upper()
    for table in migration.stage2_tables():
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in joined
    creates = [s for s in sql if s.startswith("CREATE POLICY")]
    assert len(creates) == len(migration.policy_statements())
    assert all(" TO oraone_app" in s for s in creates)
    # Pinned-user helper: NULL when unstamped, not executable by PUBLIC.
    assert "NULLIF(current_setting('app.user_id', true), '')" in joined
    assert "REVOKE ALL ON FUNCTION public.app_current_user_id() FROM PUBLIC" in joined
    assert (
        "GRANT EXECUTE ON FUNCTION public.app_current_user_id() TO oraone_app" in joined
    )


def test_downgrade_drops_only_stage2_objects():
    migration = _load(STAGE2_PATH, "rls_stage2")
    sql = _capture_sql(migration, "downgrade")
    joined = "\n".join(sql)
    for policy in migration.policy_statements():
        assert f"DROP POLICY IF EXISTS {policy.name} ON public.{policy.table}" in joined
    for table in migration.stage2_tables():
        assert f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY" in joined
    assert "DROP FUNCTION IF EXISTS public.app_current_user_id()" in joined
    # Stage-1 objects survive a stage-2 rollback.
    assert "DROP ROLE" not in joined
    assert "app_current_org_id" not in joined
    stage1 = _load(STAGE1_PATH, "rls_stage01")
    for table in stage1.CORE_TENANT_TABLES:
        assert f"public.{table} " not in joined and f"public.{table}\n" not in joined


# ───────────── org resolution stamps service context first ─────────────


class FakeSession:
    """Records set_config stamps; optionally fails like a dead connection."""

    def __init__(self, *, fail: bool = False):
        self.info: dict = {}
        self.stamps: list[tuple[str, str]] = []
        self._fail = fail
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

    async def execute(self, stmt, params=None):
        if self._fail:
            raise ConnectionError("connection dropped")
        bound = {
            key: param.value for key, param in getattr(stmt, "_bindparams", {}).items()
        }
        bound.update(params or {})
        assert "set_config" in str(stmt)
        self.stamps.append((bound["k"], bound["v"]))
        return SimpleNamespace()


def _identity_rows():
    from app.database.models.organization import Organization
    from app.database.models.organization_member import (
        MemberRole,
        MemberStatus,
        OrganizationMember,
    )
    from app.database.models.user import User, UserRole, UserStatus

    user = User(
        id=USER,
        auth_subject="sub-a",
        email="a@example.test",
        status=UserStatus.active,
        role=UserRole.user,
    )
    member = OrganizationMember(
        organization_id=ORG,
        user_id=USER,
        role=MemberRole.owner,
        status=MemberStatus.active,
    )
    return user, member, Organization(id=ORG, name="Org A")


async def test_org_resolution_stamps_service_then_tenant_context(monkeypatch):
    """Identity lookup runs under explicit service context, business
    queries under the pinned tenant — never unstamped, never bypass."""
    from app.middleware import org_context

    session = FakeSession()
    stamps_at_lookup: list[tuple[str, str]] = []

    async def _found(sess, auth_subject):
        stamps_at_lookup.extend(sess.stamps)
        return _identity_rows()

    monkeypatch.setattr(org_context, "_resolve_org_from_db", _found)
    request = SimpleNamespace(state=SimpleNamespace(), scope={})
    ctx = await org_context.get_current_organization(
        request, claims={"sub": "sub-a"}, session=session
    )
    assert ctx.organization_id == ORG
    assert stamps_at_lookup == [
        ("app.org_id", ""),
        ("app.user_id", ""),
        ("app.bypass_rls", "on"),
    ]
    assert session.stamps[-3:] == [
        ("app.org_id", str(ORG)),
        ("app.user_id", str(USER)),
        ("app.bypass_rls", "off"),
    ]


async def test_org_resolution_stamp_failure_fails_closed(monkeypatch):
    from app.middleware import org_context

    async def _must_not_run(session, auth_subject):  # pragma: no cover
        raise AssertionError("identity lookup must not run unstamped")

    monkeypatch.setattr(org_context, "_resolve_org_from_db", _must_not_run)
    request = SimpleNamespace(state=SimpleNamespace(), scope={})
    with pytest.raises(HTTPException) as exc:
        await org_context.get_current_organization(
            request, claims={"sub": "sub-a"}, session=FakeSession(fail=True)
        )
    assert exc.value.status_code == 503
