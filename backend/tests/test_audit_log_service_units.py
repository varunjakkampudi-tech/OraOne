"""Unit tests for app.services.audit_log_service.

A fake async session captures the SQLAlchemy statements instead of
executing them, so these tests pin the query construction that matters
for tenant isolation (every statement is organization-scoped), filter
handling, and limit/offset clamping. They do not prove the queries run
against a live database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.services import audit_log_service as svc


class _FakeScalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeSession:
    """Records statements; scalar() returns the count, scalars() the rows."""

    def __init__(self, total=7, rows=("row-1", "row-2")):
        self.statements = []
        self._total = total
        self._rows = list(rows)

    async def scalar(self, statement):
        self.statements.append(statement)
        return self._total

    async def scalars(self, statement):
        self.statements.append(statement)
        return _FakeScalars(self._rows)


def _sql(statement) -> str:
    return str(statement.compile(compile_kwargs={"literal_binds": True}))


class TestListLogs:
    async def test_returns_rows_and_total(self):
        session = _FakeSession(total=42, rows=["a", "b"])
        rows, total = await svc.list_logs(session, uuid.uuid4())
        assert rows == ["a", "b"]
        assert total == 42

    async def test_total_none_becomes_zero(self):
        session = _FakeSession(total=None)
        _, total = await svc.list_logs(session, uuid.uuid4())
        assert total == 0

    async def test_both_queries_organization_scoped(self):
        org_id = uuid.uuid4()
        session = _FakeSession()
        await svc.list_logs(session, org_id)
        assert len(session.statements) == 2  # count + page
        for statement in session.statements:
            sql = _sql(statement)
            assert "organization_id" in sql
            assert org_id.hex in sql

    async def test_filters_applied_to_count_and_page(self):
        user_id = uuid.uuid4()
        session = _FakeSession()
        await svc.list_logs(
            session,
            uuid.uuid4(),
            action="login",
            resource="agent",
            user_id=user_id,
        )
        for statement in session.statements:
            sql = _sql(statement)
            assert "action = 'login'" in sql
            assert "resource = 'agent'" in sql
            assert user_id.hex in sql

    async def test_no_optional_filters_by_default(self):
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4())
        page_sql = _sql(session.statements[1])
        assert "action =" not in page_sql
        assert "resource =" not in page_sql
        assert "created_at >=" not in page_sql

    async def test_newest_first_ordering(self):
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4())
        page_sql = _sql(session.statements[1])
        assert "ORDER BY audit_logs.created_at DESC, audit_logs.id DESC" in page_sql

    async def test_limit_clamped_to_max(self):
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4(), limit=9999)
        assert f"LIMIT {svc.MAX_LIMIT}" in _sql(session.statements[1])

    async def test_limit_zero_falls_back_to_default_50(self):
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4(), limit=0)
        assert "LIMIT 50" in _sql(session.statements[1])

    async def test_negative_limit_clamped_to_one(self):
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4(), limit=-5)
        assert "LIMIT 1" in _sql(session.statements[1])

    async def test_offset_clamped_and_passed_through(self):
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4(), offset=-10)
        assert "OFFSET 0" in _sql(session.statements[1])

        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4(), limit=10, offset=30)
        sql = _sql(session.statements[1])
        assert "LIMIT 10" in sql
        assert "OFFSET 30" in sql

    async def test_days_adds_recent_cutoff(self):
        before = datetime.now(timezone.utc)
        session = _FakeSession()
        await svc.list_logs(session, uuid.uuid4(), days=30)
        after = datetime.now(timezone.utc)

        params = session.statements[1].compile().params
        cutoffs = [v for v in params.values() if isinstance(v, datetime)]
        assert len(cutoffs) == 1
        assert before - timedelta(days=30) <= cutoffs[0] <= after - timedelta(days=30)
        assert "created_at >=" in _sql(session.statements[1])

    async def test_non_positive_days_adds_no_cutoff(self):
        for days in (0, -3, None):
            session = _FakeSession()
            await svc.list_logs(session, uuid.uuid4(), days=days)
            assert "created_at >=" not in _sql(session.statements[1])


class TestFacets:
    async def test_returns_actions_and_resources(self):
        session = _FakeSession(rows=["login", "logout"])
        result = await svc.facets(session, uuid.uuid4())
        assert result == {
            "actions": ["login", "logout"],
            "resources": ["login", "logout"],
        }

    async def test_both_queries_distinct_and_organization_scoped(self):
        org_id = uuid.uuid4()
        session = _FakeSession()
        await svc.facets(session, org_id)
        assert len(session.statements) == 2
        actions_sql, resources_sql = (_sql(s) for s in session.statements)
        assert "SELECT DISTINCT audit_logs.action" in actions_sql
        assert "SELECT DISTINCT audit_logs.resource" in resources_sql
        for sql in (actions_sql, resources_sql):
            assert org_id.hex in sql
        assert "ORDER BY audit_logs.action" in actions_sql
        assert "ORDER BY audit_logs.resource" in resources_sql
