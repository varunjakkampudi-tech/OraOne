"""RLS FORCE migration (0081) — static pins.

The live behaviour is proven in ``test_rls_live_pg.py``; this suite
pins the migration as data so the two-step order (widen policy
audience to PUBLIC, then FORCE) and its exact reversal cannot
regress silently.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
FORCE_PATH = VERSIONS / "20261220_0081_rls_force.py"


def _load():
    spec = importlib.util.spec_from_file_location("rls_force_0081", FORCE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_revision_chain() -> None:
    migration = _load()
    assert migration.revision == "0081_rls_force"
    assert migration.down_revision == "0080_rls_stage3_global"


def test_upgrade_widens_audience_before_force() -> None:
    source = FORCE_PATH.read_text()
    upgrade = source.split("def upgrade()")[1].split("def downgrade()")[0]
    assert upgrade.index('audience="PUBLIC"') < upgrade.index('verb="FORCE"')


def test_downgrade_reverses_in_opposite_order() -> None:
    source = FORCE_PATH.read_text()
    downgrade = source.split("def downgrade()")[1]
    assert downgrade.index('verb="NO FORCE"') < downgrade.index("audience=APP_ROLE")


def test_policy_expressions_are_preserved_not_rewritten() -> None:
    source = FORCE_PATH.read_text()
    # Expressions come back from pg_policies; the migration must not
    # hand-write a predicate that could drift from stages 1-3.
    assert "FROM pg_policies" in source
    assert "p.qual" in source and "p.with_check" in source
    # Helper names may appear only for EXECUTE grants, never as a
    # hand-written predicate call.
    assert "app_current_org_id()" not in source.split('"""', 2)[-1].replace(
        "public.{fn}()", ""
    )
    assert "GRANT EXECUTE" in source


def test_fails_loudly_without_stage_policies() -> None:
    source = FORCE_PATH.read_text()
    assert "RAISE EXCEPTION" in source
    assert "no tenant_isolation policies found" in source


def test_alembic_stamps_service_context_for_data_migrations() -> None:
    env = (VERSIONS.parent / "env.py").read_text()
    assert "app.bypass_rls" in env
