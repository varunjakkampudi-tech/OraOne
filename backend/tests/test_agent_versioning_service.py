"""Unit tests for the agent prompt versioning service.

Covers the pure snapshot/diff helpers plus the publish, list, diff and
restore flows against a fake async session, so no database is needed.
Tenant scoping lives in the queries themselves and is exercised by the
database-backed suites; here the session double only replays rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services import agent_versioning as av

ORG = uuid.uuid4()
AGENT_ID = uuid.uuid4()
USER_ID = uuid.uuid4()


def _agent(name="Support assistant"):
    return SimpleNamespace(id=AGENT_ID, organization_id=ORG, name=name)


def _config(**overrides):
    values = {
        "agent_id": AGENT_ID,
        "system_prompt": "Be helpful.",
        "temperature": Decimal("0.70"),
        "max_tokens": 1024,
        "voice": "alloy",
        "language": "en-US",
        "greeting": "Hello",
        "config": {"tone": "warm"},
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _version(**overrides):
    values = {
        "id": uuid.uuid4(),
        "agent_id": AGENT_ID,
        "organization_id": ORG,
        "version": 2,
        "label": "Launch",
        "note": None,
        "system_prompt": "Be helpful.",
        "temperature": Decimal("0.70"),
        "max_tokens": 1024,
        "voice": "alloy",
        "language": "en-US",
        "greeting": "Hello",
        "config": {"tone": "warm"},
        "is_current": True,
        "created_by": USER_ID,
        "created_at": datetime(2026, 12, 1, 10, 30, tzinfo=timezone.utc),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeSession:
    """Replays queued scalar/scalars results and records writes."""

    def __init__(self, scalars=(), rows=()):
        self._scalars = list(scalars)
        self._rows = list(rows)
        self.executed = []
        self.added = []
        self.flushes = 0

    async def scalar(self, _stmt):
        assert self._scalars, "unexpected scalar() call"
        return self._scalars.pop(0)

    async def scalars(self, _stmt):
        rows = self._rows
        return SimpleNamespace(all=lambda: rows)

    async def execute(self, stmt):
        self.executed.append(stmt)

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        self.flushes += 1

    async def refresh(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        if getattr(row, "created_at", None) is None:
            row.created_at = datetime(2026, 12, 2, tzinfo=timezone.utc)


# --------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (0, 0.0),
        (1, 1.0),
        ("0.5", 0.5),
        (Decimal("0.70"), 0.7),
        ("not-a-number", None),
        (object(), None),
    ],
)
def test_num_coerces_or_returns_none(value, expected):
    assert av._num(value) == expected


def test_iso_converts_to_utc_and_handles_none():
    assert av._iso(None) is None
    ist = timezone(timedelta(hours=5, minutes=30))
    moment = datetime(2026, 12, 1, 16, 0, tzinfo=ist)
    assert av._iso(moment) == "2026-12-01T10:30:00+00:00"


def test_config_snapshot_without_config_uses_defaults():
    assert av._config_snapshot(None, _agent()) == {
        "system_prompt": None,
        "temperature": 0.70,
        "max_tokens": 1024,
        "voice": None,
        "language": "en-US",
        "greeting": None,
        "config": {},
    }


def test_config_snapshot_materialises_config_row():
    snap = av._config_snapshot(_config(config=None), _agent())
    assert snap["system_prompt"] == "Be helpful."
    assert snap["temperature"] == 0.7
    assert isinstance(snap["temperature"], float)
    assert snap["config"] == {}


def test_version_payload_serialises_ids_and_numbers():
    row = _version(config=None, created_by=None, created_at=None)
    payload = av._version_payload(row)
    assert payload["id"] == str(row.id)
    assert payload["temperature"] == 0.7
    assert payload["config"] == {}
    assert payload["created_by"] is None
    assert payload["created_at"] is None
    assert payload["is_current"] is True


def test_line_diff_identical_prompts():
    result = av._line_diff("a\nb", "a\nb")
    assert result == {
        "added": 0,
        "removed": 0,
        "similarity": 100.0,
        "changed": False,
        "lines": [],
    }


def test_line_diff_none_and_empty_are_equivalent():
    assert av._line_diff(None, "")["changed"] is False
    result = av._line_diff(None, "new line")
    assert result["added"] == 1
    assert result["removed"] == 0
    assert result["changed"] is True
    assert {"type": "add", "text": "new line"} in result["lines"]


def test_line_diff_counts_added_removed_and_context():
    result = av._line_diff("keep\nold\nend", "keep\nnew\nend")
    assert result["added"] == 1
    assert result["removed"] == 1
    kinds = [(line["type"], line["text"]) for line in result["lines"]]
    assert ("context", "keep") in kinds
    assert ("remove", "old") in kinds
    assert ("add", "new") in kinds
    assert result["lines"][0]["type"] == "hunk"
    assert 0 < result["similarity"] < 100


@pytest.mark.parametrize(
    ("old", "new", "added", "removed", "text"),
    [
        # A removed Markdown rule is a prompt line, not a diff header.
        ("intro\n---\nkeep", "intro\nkeep", 0, 1, "---"),
        # An added line starting with +++ is content, not a diff header.
        ("keep", "keep\n+++ new section", 1, 0, "+++ new section"),
        ("--old bullet", "keep", 1, 1, "--old bullet"),
        ("keep", "++new bullet", 1, 1, "++new bullet"),
    ],
)
def test_line_diff_keeps_lines_that_look_like_diff_headers(
    old, new, added, removed, text
):
    result = av._line_diff(old, new)
    assert result["changed"] is True
    assert result["added"] == added
    assert result["removed"] == removed
    assert text in [line["text"] for line in result["lines"]]


def test_field_changes_reports_only_changed_fields_in_order():
    left = {
        "temperature": 0.7,
        "max_tokens": 1024,
        "voice": "alloy",
        "language": "en-US",
        "greeting": "Hello",
        "system_prompt": "ignored here",
    }
    right = dict(left, temperature=0.2, greeting=None, system_prompt="other")
    assert av._field_changes(left, right) == [
        {"field": "Temperature", "from": 0.7, "to": 0.2},
        {"field": "Greeting", "from": "Hello", "to": None},
    ]
    assert av._field_changes(left, dict(left)) == []
    # Missing keys compare as None on both sides.
    assert av._field_changes({}, {}) == []


# --------------------------------------------------------------------- #
# Flows against a fake session
# --------------------------------------------------------------------- #


async def test_list_versions_unknown_agent():
    session = FakeSession(scalars=[None])
    result = await av.list_versions(session, ORG, AGENT_ID)
    assert result == {"found": False, "agent_id": str(AGENT_ID), "versions": []}


async def test_list_versions_returns_current_and_history():
    rows = [_version(version=2), _version(version=1, is_current=False)]
    session = FakeSession(scalars=[_agent(), _config()], rows=rows)
    result = await av.list_versions(session, ORG, AGENT_ID)
    assert result["found"] is True
    assert result["agent_name"] == "Support assistant"
    assert result["count"] == 2
    assert [v["version"] for v in result["versions"]] == [2, 1]
    assert result["current"]["system_prompt"] == "Be helpful."


async def test_publish_unknown_agent_writes_nothing():
    session = FakeSession(scalars=[None])
    assert await av.publish_version(session, ORG, AGENT_ID, USER_ID) == {"found": False}
    assert session.added == []
    assert session.executed == []


async def test_publish_freezes_snapshot_as_next_version():
    session = FakeSession(scalars=[_agent(), _config(), 2])
    result = await av.publish_version(session, ORG, AGENT_ID, USER_ID)
    assert result["found"] is True
    payload = result["version"]
    assert payload["version"] == 3
    assert payload["label"] == "Version 3"
    assert payload["is_current"] is True
    assert payload["created_by"] == str(USER_ID)
    (row,) = session.added
    assert row.organization_id == ORG
    assert row.system_prompt == "Be helpful."
    assert row.temperature == 0.7
    # Previous current snapshot is demoted before the new row is added.
    assert len(session.executed) == 1


async def test_publish_first_version_without_config_uses_defaults():
    session = FakeSession(scalars=[_agent(), None, None])
    result = await av.publish_version(
        session, ORG, AGENT_ID, None, label="First", note="kickoff"
    )
    payload = result["version"]
    assert payload["version"] == 1
    assert payload["label"] == "First"
    assert payload["note"] == "kickoff"
    assert payload["temperature"] == 0.7
    assert payload["language"] == "en-US"
    assert payload["created_by"] is None


async def test_diff_unknown_agent_and_missing_version():
    session = FakeSession(scalars=[None])
    assert await av.diff_versions(session, ORG, AGENT_ID, 1, 2) == {"found": False}

    session = FakeSession(scalars=[_agent(), None, _version()])
    result = await av.diff_versions(session, ORG, AGENT_ID, 9, 2)
    assert result == {"found": False, "reason": "version_not_found"}


async def test_diff_current_against_published_version():
    published = _version(
        version=1, label=None, system_prompt="Be brief.", temperature=Decimal("0.20")
    )
    # Agent, published row (from), live config (to=None means current).
    session = FakeSession(scalars=[_agent(), published, _config()])
    result = await av.diff_versions(session, ORG, AGENT_ID, 1, None)
    assert result["found"] is True
    assert result["from"] == {"version": 1, "label": "Version 1"}
    assert result["to"] == {"version": 0, "label": "Current (unpublished)"}
    assert result["prompt_diff"]["added"] == 1
    assert result["prompt_diff"]["removed"] == 1
    assert result["field_changes"] == [{"field": "Temperature", "from": 0.2, "to": 0.7}]


async def test_restore_unknown_agent_and_missing_version():
    session = FakeSession(scalars=[None])
    assert await av.restore_version(session, ORG, AGENT_ID, USER_ID, 1) == {
        "found": False
    }
    session = FakeSession(scalars=[_agent(), None])
    result = await av.restore_version(session, ORG, AGENT_ID, USER_ID, 9)
    assert result == {"found": False, "reason": "version_not_found"}
    assert session.added == []


async def test_restore_copies_snapshot_and_records_new_version():
    src = _version(
        version=1,
        system_prompt="Old prompt",
        temperature=None,
        max_tokens=None,
        voice=None,
        language=None,
        greeting=None,
        config=None,
    )
    live = _config()
    # Restore: agent, source row, live config. Publish: agent, config, max.
    session = FakeSession(scalars=[_agent(), src, live, _agent(), live, 2])
    result = await av.restore_version(session, ORG, AGENT_ID, USER_ID, 1)
    assert result["found"] is True
    assert result["restored_from"] == 1
    assert result["version"]["version"] == 3
    assert result["version"]["label"] == "Restore of v1"
    # Fields the snapshot leaves unset keep their live values.
    assert live.system_prompt == "Old prompt"
    assert live.temperature == Decimal("0.70")
    assert live.max_tokens == 1024
    assert live.language == "en-US"
    # Nullable fields are restored as-is, including clearing them.
    assert live.voice is None
    assert live.greeting is None
    assert live.config == {}
