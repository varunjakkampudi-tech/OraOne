"""RLS stage 0+1 — fail-closed context plumbing + core-table policies.

No live PostgreSQL needed: the plumbing is exercised against fake
sessions (including a failing one, which must now raise instead of
logging-and-continuing), the re-stamp listener against a fake
connection, and migration ``0078_rls_stage01`` is checked as a contract
(role attributes, ENABLE-not-FORCE, fail-closed predicate, downgrade)
plus a drift guard that every policy table really exists in the ORM
with an ``organization_id`` column.

Live enforcement (connecting as ``oraone_app`` and proving cross-tenant
reads return zero rows) is a cutover-stage gate; see
``docs/security/ROW-LEVEL-SECURITY.md``.
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.database.rls import (
    SESSION_INFO_KEY,
    RLSContext,
    RLSContextError,
    _restamp_on_begin,
    clear_rls_context,
    scoped_rls_context,
    stamp_org_context,
    stamp_service_context,
    stamp_user_context,
)

BACKEND = Path(__file__).resolve().parents[1]
MIGRATION_PATH = BACKEND / "alembic" / "versions" / "20261219_0078_rls_stage01.py"

ORG = uuid.UUID("11111111-1111-1111-1111-111111111111")
USER = uuid.UUID("22222222-2222-2222-2222-222222222222")


class FakeSession:
    """Records set_config stamps; optionally fails like a dead connection."""

    def __init__(self, *, dialect: str | None = "postgresql", fail: bool = False):
        self.info: dict = {}
        self.stamps: list[tuple[str, str]] = []
        self._fail = fail
        self.bind = (
            SimpleNamespace(dialect=SimpleNamespace(name=dialect))
            if dialect is not None
            else None
        )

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


def _load_migration():
    spec = importlib.util.spec_from_file_location("rls_stage01", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ───────────────────── stage 0: context plumbing ─────────────────────


async def test_stamp_org_context_pins_org_user_and_bypass_off():
    session = FakeSession()
    await stamp_org_context(session, organization_id=ORG, user_id=USER)
    assert session.stamps == [
        ("app.org_id", str(ORG)),
        ("app.user_id", str(USER)),
        ("app.bypass_rls", "off"),
    ]
    assert session.info[SESSION_INFO_KEY] == RLSContext(
        organization_id=ORG, user_id=USER
    )


async def test_stamp_failure_fails_closed():
    """Regression: the old stamp logged a warning and continued unstamped."""
    session = FakeSession(fail=True)
    with pytest.raises(RLSContextError):
        await stamp_org_context(session, organization_id=ORG, user_id=USER)
    assert SESSION_INFO_KEY not in session.info


async def test_stamp_unknown_dialect_still_fails_closed():
    session = FakeSession(dialect=None, fail=True)
    with pytest.raises(RLSContextError):
        await stamp_org_context(session, organization_id=ORG)


async def test_stamp_skips_known_non_postgres_dialect():
    session = FakeSession(dialect="sqlite", fail=True)
    await stamp_org_context(session, organization_id=ORG, user_id=USER)
    assert session.stamps == []
    assert session.info[SESSION_INFO_KEY].organization_id == ORG


async def test_service_context_is_explicit_and_clears_org():
    session = FakeSession()
    await stamp_service_context(session, user_id=USER, reason="platform_admin")
    assert session.stamps == [
        ("app.org_id", ""),
        ("app.user_id", str(USER)),
        ("app.bypass_rls", "on"),
    ]


def test_context_shape_is_validated():
    with pytest.raises(ValueError):
        RLSContext()  # neither tenant nor explicit bypass
    with pytest.raises(ValueError):
        RLSContext(organization_id=ORG, service_bypass=True)


async def test_user_only_context_pins_user_without_org_or_bypass():
    session = FakeSession()
    await stamp_user_context(session, user_id=USER)
    assert session.stamps == [
        ("app.org_id", ""),
        ("app.user_id", str(USER)),
        ("app.bypass_rls", "off"),
    ]
    assert session.info[SESSION_INFO_KEY] == RLSContext(user_id=USER)


async def test_scoped_context_restores_previous_pin():
    """A scoped service stamp must not leak bypass past the block."""
    session = FakeSession()
    await stamp_org_context(session, organization_id=ORG, user_id=USER)
    async with scoped_rls_context(
        session, RLSContext(service_bypass=True), reason="catalogue_seed"
    ):
        assert session.info[SESSION_INFO_KEY].service_bypass is True
    assert session.info[SESSION_INFO_KEY] == RLSContext(
        organization_id=ORG, user_id=USER
    )
    assert session.stamps[-3:] == [
        ("app.org_id", str(ORG)),
        ("app.user_id", str(USER)),
        ("app.bypass_rls", "off"),
    ]


async def test_scoped_context_clears_when_no_previous_pin():
    session = FakeSession()
    async with scoped_rls_context(
        session, RLSContext(service_bypass=True), reason="invite_preview"
    ):
        assert SESSION_INFO_KEY in session.info
    assert SESSION_INFO_KEY not in session.info


async def test_clear_rls_context_drops_pin():
    session = FakeSession()
    await stamp_org_context(session, organization_id=ORG, user_id=USER)
    session.stamps.clear()
    await clear_rls_context(session)
    assert SESSION_INFO_KEY not in session.info
    assert session.stamps == [
        ("app.org_id", ""),
        ("app.user_id", ""),
        ("app.bypass_rls", ""),
    ]


def test_restamp_on_begin_reapplies_context_after_commit():
    """The after_begin listener is what survives mid-request commit()s."""
    executed: list[dict] = []

    class FakeConnection:
        dialect = SimpleNamespace(name="postgresql")

        def execute(self, stmt, params=None):
            assert "set_config" in str(stmt)
            executed.append(params)

    session = SimpleNamespace(
        info={SESSION_INFO_KEY: RLSContext(organization_id=ORG, user_id=USER)}
    )
    _restamp_on_begin(session, None, FakeConnection())
    assert executed == [
        {"k": "app.org_id", "v": str(ORG)},
        {"k": "app.user_id", "v": str(USER)},
        {"k": "app.bypass_rls", "v": "off"},
    ]


def test_restamp_on_begin_no_context_no_sql():
    class ExplodingConnection:
        dialect = SimpleNamespace(name="postgresql")

        def execute(self, stmt, params=None):  # pragma: no cover
            raise AssertionError("must not execute without a pinned context")

    _restamp_on_begin(SimpleNamespace(info={}), None, ExplodingConnection())


async def test_org_dependency_returns_503_when_stamp_fails(monkeypatch):
    """get_current_organization must refuse, not serve unstamped."""
    from app.database.models.organization import Organization
    from app.database.models.organization_member import (
        MemberRole,
        MemberStatus,
        OrganizationMember,
    )
    from app.database.models.user import User, UserRole, UserStatus
    from app.middleware import org_context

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
    org = Organization(id=ORG, name="Org A")

    async def _found(session, auth_subject):
        return user, member, org

    monkeypatch.setattr(org_context, "_resolve_org_from_db", _found)
    request = SimpleNamespace(state=SimpleNamespace(), scope={})
    with pytest.raises(HTTPException) as exc:
        await org_context.get_current_organization(
            request, claims={"sub": "sub-a"}, session=FakeSession(fail=True)
        )
    assert exc.value.status_code == 503


# ───────────────────── stage 1: migration contract ─────────────────────


def test_migration_revision_chain():
    migration = _load_migration()
    assert migration.revision == "0078_rls_stage01"
    assert migration.down_revision == "0077_conversation_assigned_to"


def test_core_tables_exist_in_orm_with_organization_id():
    """Drift guard: a policy on a renamed/org-less table must fail here."""
    from app.database import models  # noqa: F401  (registers all tables)
    from app.database.base import Base

    migration = _load_migration()
    assert len(migration.CORE_TENANT_TABLES) >= 10
    for table_name in migration.CORE_TENANT_TABLES:
        table = Base.metadata.tables.get(table_name)
        assert table is not None, f"{table_name} not in ORM metadata"
        assert "organization_id" in table.columns, (
            f"{table_name} has no organization_id column to scope by"
        )
    # Identity tables are deliberately excluded until a pre-auth
    # user-scoped policy exists (org resolution reads them unstamped).
    for excluded in ("users", "organizations", "organization_members"):
        assert excluded not in migration.CORE_TENANT_TABLES


def test_migration_sql_is_fail_closed_and_not_forced():
    source = MIGRATION_PATH.read_text()
    # Non-owner, non-superuser, cannot bypass, cannot log in yet, and no
    # password is ever committed in the migration.
    for attribute in ("NOLOGIN", "NOSUPERUSER", "NOBYPASSRLS", "NOCREATEROLE"):
        assert attribute in source
    assert "PASSWORD" not in source.upper().replace("NO PASSWORD", "")
    # ENABLE only: FORCE waits for the cutover stage (see module docstring).
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "FORCE ROW LEVEL SECURITY" not in source
    # Fail-closed predicate on both read and write paths.
    assert "app_current_org_id()" in source
    assert "NULLIF(current_setting('app.org_id', true), '')" in source
    assert "WITH CHECK" in source
    assert "OR true" not in source.lower()
    # Rollback path exists.
    assert "DISABLE ROW LEVEL SECURITY" in source
    assert "DROP POLICY IF EXISTS" in source
    assert "DROP ROLE" in source
