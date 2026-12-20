"""Unit tests for the config console store helpers with a fake session."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from app.services.config_console import store

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)
ACTOR = str(uuid.uuid4())


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class FakeSession:
    def __init__(self, rows=None):
        self._rows = rows or []
        self.added = []
        self.executed = []

    async def execute(self, stmt):
        self.executed.append(stmt)
        return _Result(self._rows)

    def add(self, obj):
        self.added.append(obj)


async def test_fetch_helpers():
    rows = [SimpleNamespace(name="LOG_LEVEL")]
    session = FakeSession(rows=rows)
    assert await store._fetch_rows(session, "local") == rows
    assert await store._fetch_drafts(session, "local") == rows
    assert await store._fetch_publish_events(session, "local", 5) == rows
    assert len(session.executed) == 3


async def test_upsert_row_insert_and_update():
    session = FakeSession()
    await store._upsert_row(
        session,
        existing=None,
        environment="local",
        name="LOG_LEVEL",
        value_encrypted="enc",
        actor_id=ACTOR,
        now=NOW,
    )
    assert len(session.added) == 1
    assert session.added[0].name == "LOG_LEVEL"

    existing = SimpleNamespace(value_encrypted="old", updated_by=None, updated_at=None)
    await store._upsert_row(
        session,
        existing=existing,
        environment="local",
        name="LOG_LEVEL",
        value_encrypted="new",
        actor_id="not-a-uuid",
        now=NOW,
    )
    assert existing.value_encrypted == "new"
    assert existing.updated_by is None
    assert existing.updated_at == NOW


async def test_upsert_draft_insert_and_update():
    session = FakeSession()
    await store._upsert_draft(
        session,
        existing=None,
        environment="production",
        name="LOG_LEVEL",
        action="set",
        value_encrypted="enc",
        actor_id=ACTOR,
        now=NOW,
    )
    assert session.added[0].action == "set"

    existing = SimpleNamespace(
        action="set", value_encrypted="enc", updated_by=None, updated_at=None
    )
    await store._upsert_draft(
        session,
        existing=existing,
        environment="production",
        name="LOG_LEVEL",
        action="clear",
        value_encrypted=None,
        actor_id=ACTOR,
        now=NOW,
    )
    assert existing.action == "clear" and existing.value_encrypted is None


async def test_delete_helpers_and_publish_event():
    session = FakeSession()
    await store._delete_row(session, environment="local", name="LOG_LEVEL")
    await store._delete_draft(session, environment="local", name="LOG_LEVEL")
    await store._delete_drafts(session, environment="local")
    assert len(session.executed) == 3

    event = SimpleNamespace(environment="local")
    store._add_publish_event(session, event)
    assert session.added == [event]
