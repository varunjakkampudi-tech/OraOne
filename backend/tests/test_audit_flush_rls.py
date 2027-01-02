"""Regression: audit flush must stamp the tenant context RLS requires.

``audit_logs`` carries the stage-2 ``tenant_isolation`` policy
(migration 0079): an INSERT is admitted only when the session is pinned
to the row's organization (``app.org_id``) or an explicit service
bypass is stamped; NULL-org platform rows need the bypass. The buffer
in ``app.services.audit`` is process-global, so one flush can hold
records for several organizations plus platform records, while the
sessions handed to ``flush_pending`` are an unstamped middleware
session, a tenant-stamped request session, or a platform session.

The fake session below enforces that policy exactly where PostgreSQL
would: ``set_config`` stamps are transaction-local (cleared by commit
and rollback, re-applied from ``session.info`` when a new transaction
begins, mirroring ``app.database.rls``), and a commit whose rows do not
match the pinned context raises a policy violation.
"""

from __future__ import annotations

import uuid
from collections import deque
from types import SimpleNamespace

import pytest

from app.database.rls import SESSION_INFO_KEY, RLSContext
from app.services import audit as audit_service

ORG_A = uuid.uuid4()
ORG_B = uuid.uuid4()
USER = uuid.uuid4()


class RLSEnforcingSession:
    """AsyncSession stand-in enforcing the audit_logs RLS policy."""

    def __init__(self, *, context: RLSContext | None = None):
        self.info: dict = {}
        if context is not None:
            self.info[SESSION_INFO_KEY] = context
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        self.settings: dict[str, str] = {}
        if context is not None:
            self.settings = dict(context.settings())
        self.pending: list = []
        self.committed: list = []
        # Organizations whose commit should fail (transient DB error).
        self.fail_orgs: set = set()
        self.rollbacks = 0

    # -- RLS plumbing -------------------------------------------------
    def _begin_transaction(self) -> None:
        """after_begin: re-pin the stored context on a fresh transaction."""
        if self.settings:
            return
        context = self.info.get(SESSION_INFO_KEY)
        if context is not None:
            self.settings = dict(context.settings())

    async def execute(self, statement, params=None):
        self._begin_transaction()
        values = dict(params or {})
        if not values:
            values = dict(statement.compile().params)
        if "k" in values and "v" in values:  # set_config(:k, :v, true)
            self.settings[values["k"]] = values["v"]
        return SimpleNamespace(rowcount=0)

    # -- session surface ----------------------------------------------
    def add_all(self, rows) -> None:
        self._begin_transaction()
        self.pending.extend(rows)

    async def commit(self) -> None:
        self._begin_transaction()
        bypass = self.settings.get("app.bypass_rls") == "on"
        pinned = self.settings.get("app.org_id") or None
        for row in self.pending:
            if row.organization_id in self.fail_orgs:
                raise RuntimeError("simulated database failure")
            row_org = str(row.organization_id) if row.organization_id else None
            if not bypass and row_org != pinned:
                raise RuntimeError(
                    'new row violates row-level security policy for table "audit_logs"'
                )
        self.committed.extend(self.pending)
        self.pending = []
        # set_config(..., true) is transaction-local: COMMIT drops it.
        self.settings = {}

    async def rollback(self) -> None:
        self.rollbacks += 1
        self.pending = []
        self.settings = {}


@pytest.fixture
def pending(monkeypatch):
    buffer: deque = deque(maxlen=5000)
    monkeypatch.setattr(audit_service, "_PENDING", buffer)
    return buffer


def _audit(action: str, organization_id, resource: str = "call_campaign") -> None:
    audit_service.audit(
        action,
        resource=resource,
        organization_id=organization_id,
        user_id=str(USER),
        resource_id=str(uuid.uuid4()),
    )


async def test_flush_on_unstamped_middleware_session_persists_campaign_start(pending):
    """The audit-flush middleware opens a fresh, unstamped session.

    Starting a campaign buffers an audit record; the flush after the
    request must pin that record's organization itself instead of
    inserting unstamped (policy violation) and re-queueing forever.
    """
    _audit("start", str(ORG_A))
    session = RLSEnforcingSession()  # no context, like the middleware

    assert await audit_service.flush_pending(session) == 1
    assert [row.organization_id for row in session.committed] == [ORG_A]
    assert not pending
    # The flush must not leave a tenant (or bypass) pinned behind it.
    assert SESSION_INFO_KEY not in session.info


async def test_flush_mixed_orgs_and_platform_rows_on_tenant_session(pending):
    """A tenant-stamped request session flushing the global buffer.

    Records for another organization and NULL-org platform records
    cannot be inserted under this tenant's pin; each group needs its
    own stamp, and the caller's tenant context must be restored so
    the rest of the request stays tenant-scoped.
    """
    _audit("start", str(ORG_B))
    _audit("publish", "platform", resource="admin_config")
    _audit("pause", str(ORG_A))
    _audit("start", str(ORG_B))
    context = RLSContext(organization_id=ORG_A, user_id=USER)
    session = RLSEnforcingSession(context=context)

    assert await audit_service.flush_pending(session) == 4
    assert sorted(
        str(row.organization_id) if row.organization_id else ""
        for row in session.committed
    ) == sorted([str(ORG_A), str(ORG_B), str(ORG_B), ""])
    assert not pending
    assert session.info[SESSION_INFO_KEY] == context


async def test_one_failing_group_does_not_poison_the_rest(pending):
    """A failed group is re-queued alone; the rest still persists.

    Before the fix the whole batch failed and was re-queued as one
    poison batch, so no audit record ever reached the table again.
    """
    _audit("start", str(ORG_A))
    _audit("start", str(ORG_B))
    session = RLSEnforcingSession()
    session.fail_orgs = {ORG_B}

    assert await audit_service.flush_pending(session) == 1
    assert [row.organization_id for row in session.committed] == [ORG_A]
    assert len(pending) == 1
    assert pending[0]["organization_id"] == str(ORG_B)

    # The retry persists only the failed record: no duplicate of ORG_A.
    session.fail_orgs = set()
    assert await audit_service.flush_pending(session) == 1
    assert [row.organization_id for row in session.committed] == [ORG_A, ORG_B]
    assert not pending
