"""RLS stamps for workers, inbound webhooks and identity bootstrap.

Background sessions claim/sweep across tenants, inbound webhooks resolve
their tenant from a binding, and identity paths run before a tenant can
be pinned. Each must stamp an explicit reason-logged context — unstamped
means zero rows once policies bite for ``oraone_app``, and a stamp
failure must abort/503, never continue unstamped.
"""

from __future__ import annotations

import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.auth import routes as auth_routes
from app.api.voice import routes as voice_routes
from app.database.rls import (
    SESSION_INFO_KEY,
    RLSContext,
    RLSContextError,
    service_session,
)

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")


class FakeSession:
    def __init__(self, scalar_result=None, fail_stamp=False) -> None:
        self.info: dict = {}
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        self.scalar_result = scalar_result
        self.fail_stamp = fail_stamp
        self.scalar_ctx: RLSContext | None = None

    async def execute(self, stmt, params=None):
        if self.fail_stamp:
            raise RuntimeError("set_config unavailable")
        return SimpleNamespace()

    async def scalar(self, stmt):
        self.scalar_ctx = self.info.get(SESSION_INFO_KEY)
        return self.scalar_result


def _maker(session: FakeSession):
    @asynccontextmanager
    async def _cm():
        yield session

    return lambda: _cm()


async def test_service_session_stamps_before_work():
    session = FakeSession()
    async with service_session(_maker(session), reason="test_worker") as opened:
        assert opened is session
        assert session.info[SESSION_INFO_KEY].service_bypass is True


async def test_service_session_stamp_failure_aborts():
    session = FakeSession(fail_stamp=True)
    with pytest.raises(RLSContextError):
        async with service_session(_maker(session), reason="test_worker"):
            pass  # pragma: no cover - stamp must raise first


async def test_voice_binding_resolution_scoped_then_org_stamped():
    binding = SimpleNamespace(organization_id=ORG, agent_id=uuid.uuid4())
    session = FakeSession(scalar_result=binding)
    assert await voice_routes._resolve_binding(session, "+15550001111") is binding
    assert session.scalar_ctx is not None
    assert session.scalar_ctx.service_bypass is True
    assert session.info[SESSION_INFO_KEY] == RLSContext(organization_id=ORG)


async def test_voice_unbound_number_leaves_no_context():
    session = FakeSession(scalar_result=None)
    assert await voice_routes._resolve_binding(session, "+15550001111") is None
    assert SESSION_INFO_KEY not in session.info


async def test_identity_bootstrap_stamps_service_context():
    session = FakeSession()
    await auth_routes._stamp_identity_bootstrap(session)
    assert session.info[SESSION_INFO_KEY].service_bypass is True


async def test_identity_bootstrap_stamp_failure_is_503():
    session = FakeSession(fail_stamp=True)
    with pytest.raises(HTTPException) as excinfo:
        await auth_routes._stamp_identity_bootstrap(session)
    assert excinfo.value.status_code == 503


def test_no_unstamped_background_sessions():
    """Every own-session site outside get_db must go through service_session.

    Request sessions are stamped by their dependencies (org/platform/
    identity/webhook handlers); background code opening its own session
    must use the stamped helper so a new worker cannot silently run
    unstamped at cutover.
    """
    backend = Path(__file__).resolve().parents[1]
    offenders = []
    pattern = re.compile(
        r"async with (Maker\(\)|AsyncSessionLocal\(\)|db_session\.AsyncSessionLocal\(\))"
    )
    for path in list((backend / "app").rglob("*.py")) + [backend / "worker.py"]:
        if path.name == "session.py" and path.parent.name == "database":
            continue  # get_db: stamped by route dependencies
        if pattern.search(path.read_text()):
            offenders.append(str(path.relative_to(backend)))
    assert offenders == []
