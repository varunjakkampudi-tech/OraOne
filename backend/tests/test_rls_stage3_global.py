"""RLS stage 3 prep — policies on the global/platform tables.

No live PostgreSQL in this suite (same contract style as
``test_rls_stage01.py`` / ``test_rls_stage2.py``): migration
``0080_rls_stage3_global`` is checked as data — with it, every ORM
table carries a policy exactly once across stages 1-3, every
predicate is fail-closed with an explicit service-context bypass (no
public-insert ``true`` anywhere), catalogue/global reads cannot be
turned into writes or deletes, and ``feature_flag_overrides`` only
exposes the pinned tenant's organisation-scope rows.

Live enforcement (connecting as ``oraone_app`` and proving cross-tenant
reads return zero rows) remains a cutover-stage gate; see
``docs/security/ROW-LEVEL-SECURITY.md``.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
STAGE1_PATH = VERSIONS / "20261219_0078_rls_stage01.py"
STAGE2_PATH = VERSIONS / "20261219_0079_rls_stage2.py"
STAGE3_PATH = VERSIONS / "20261220_0080_rls_stage3_global.py"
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

EXPECTED_TABLES = {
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
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    assert migration.revision == "0080_rls_stage3_global"
    assert migration.down_revision == "0079_rls_stage2"


def test_every_orm_table_now_carries_a_policy_exactly_once():
    """Stages 1+2+3 cover the whole schema; nothing left unclassified."""
    stage1 = _load(STAGE1_PATH, "rls_stage01")
    stage2 = _load(STAGE2_PATH, "rls_stage2")
    stage3 = _load(STAGE3_PATH, "rls_stage3_global")
    core = set(stage1.CORE_TENANT_TABLES)
    tenant = set(stage2.stage2_tables())
    global_tables = set(stage3.stage3_tables())
    later: set[str] = set()
    for path in LATER_TENANT_MIGRATIONS:
        later |= set(_load(path, path.stem).TENANT_TABLES)
    later_global: set[str] = set()
    for path in LATER_GLOBAL_MIGRATIONS:
        later_global |= set(_load(path, path.stem).GLOBAL_TABLES)
    assert global_tables == EXPECTED_TABLES
    assert not (core & tenant)
    assert not (core & global_tables)
    assert not (tenant & global_tables)
    assert not (later & (core | tenant | global_tables))
    assert not (later_global & (core | tenant | global_tables | later))
    assert core | tenant | global_tables | later | later_global == set(
        _all_orm_tables()
    )


def test_global_tables_have_no_org_column_to_scope_by():
    """These nine needed per-table decisions precisely because the
    stage-1/2 ``organization_id`` predicate cannot apply to them."""
    tables = _all_orm_tables()
    for name in EXPECTED_TABLES:
        assert "organization_id" not in tables[name].columns, name
    # feature_flag_overrides is scope-keyed instead.
    columns = tables["feature_flag_overrides"].columns
    assert "scope" in columns and "scope_value" in columns


def test_every_policy_is_fail_closed_with_explicit_service_bypass():
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    for policy in migration.policy_statements():
        for predicate in (policy.using, policy.with_check):
            if predicate is None:
                continue
            assert "current_setting('app.bypass_rls', true) = 'on'" in predicate
            # No public-insert / fail-open predicate anywhere.
            assert predicate.strip().lower() != "true"
            assert "OR true" not in predicate.lower()
        if policy.command == "ALL":
            assert policy.using == policy.with_check


def test_service_only_tables_admit_nothing_but_service_context():
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    assert set(migration.SERVICE_ONLY_TABLES) == {
        "admin_config_drafts",
        "admin_config_overrides",
        "admin_config_publish_events",
        "contact_submissions",
        "error_events",
        "newsletter_subscribers",
    }
    by_table = {p.table: p for p in migration.policy_statements()}
    for table in migration.SERVICE_ONLY_TABLES:
        policy = by_table[table]
        assert policy.command == "ALL"
        # Bypass alone: no stamped-tenant or pinned-user alternative,
        # so tenant sessions cannot read submissions/config/errors.
        assert "app_current_org_id()" not in policy.using
        assert "app_current_user_id()" not in policy.using


def test_catalogue_read_cannot_write_or_delete():
    """plans/products: stamped SELECT, service-only writes.

    DELETE is governed by USING alone, so the global-read allowance
    must live in a SELECT-only policy (same reasoning as feature_flags
    in stage 2).
    """
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    assert set(migration.GLOBAL_READ_TABLES) == {"plans", "products"}
    for table in migration.GLOBAL_READ_TABLES:
        policies = [p for p in migration.policy_statements() if p.table == table]
        assert {p.command for p in policies} == {
            "SELECT",
            "INSERT",
            "UPDATE",
            "DELETE",
        }
        by_command = {p.command: p for p in policies}
        select = by_command["SELECT"].using
        # Stamped sessions only: unstamped reads nothing.
        assert "app_current_org_id() IS NOT NULL" in select
        assert "app_current_user_id() IS NOT NULL" in select
        for command in ("INSERT", "UPDATE", "DELETE"):
            policy = by_command[command]
            for predicate in (policy.using, policy.with_check):
                if predicate is not None:
                    assert "IS NOT NULL" not in predicate
                    assert "app_current_org_id()" not in predicate


def test_feature_flag_overrides_expose_only_own_org_scope_rows():
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    policies = [
        p for p in migration.policy_statements() if p.table == "feature_flag_overrides"
    ]
    assert {p.command for p in policies} == {"SELECT", "INSERT", "UPDATE", "DELETE"}
    by_command = {p.command: p for p in policies}
    select = by_command["SELECT"].using
    assert "scope = 'organization'" in select
    assert "scope_value = public.app_current_org_id()::text" in select
    # Cohort rows (email-hash scope_value) match no tenant predicate:
    # the scope literal above is the only non-bypass way in.
    assert "cohort" not in select
    for command in ("INSERT", "UPDATE", "DELETE"):
        policy = by_command[command]
        for predicate in (policy.using, policy.with_check):
            if predicate is not None:
                assert "scope" not in predicate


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
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    sql = _capture_sql(migration, "upgrade")
    joined = "\n".join(sql)
    assert "FORCE ROW LEVEL SECURITY" not in joined
    assert "PASSWORD" not in joined.upper()
    for table in migration.stage3_tables():
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in joined
    creates = [s for s in sql if s.startswith("CREATE POLICY")]
    assert len(creates) == len(migration.policy_statements())
    assert all(" TO oraone_app" in s for s in creates)


def test_downgrade_drops_only_stage3_objects():
    migration = _load(STAGE3_PATH, "rls_stage3_global")
    sql = _capture_sql(migration, "downgrade")
    joined = "\n".join(sql)
    for policy in migration.policy_statements():
        assert f"DROP POLICY IF EXISTS {policy.name} ON public.{policy.table}" in joined
    for table in migration.stage3_tables():
        assert f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY" in joined
    # Stage-1/2 objects survive a stage-3-prep rollback.
    assert "DROP ROLE" not in joined
    assert "DROP FUNCTION" not in joined
    stage1 = _load(STAGE1_PATH, "rls_stage01")
    stage2 = _load(STAGE2_PATH, "rls_stage2")
    for table in list(stage1.CORE_TENANT_TABLES) + list(stage2.stage2_tables()):
        assert f"public.{table} " not in joined and f"public.{table}\n" not in joined
