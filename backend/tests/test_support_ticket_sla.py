"""Support-ticket SLA tracking (Super Admin section 4).

Targets: start work within 24 hours of receipt, resolve within 72
hours. The per-ticket state is derived in Python from the stored
timestamps; the list filter and summary use the SQL form of the same
rules. These tests pin both derivations to the same boundary
behaviour — including the deadline instant itself (due soon / met,
never breached / missed) and the honest ``unknown`` state when the
timestamps cannot decide.

The open-ticket and unknown SQL conditions are executed against an
in-memory SQLite table. The resolved-duration conditions subtract two
timestamps, which is interval arithmetic on PostgreSQL (the
production database) and not meaningful on SQLite, so those two are
pinned by their compiled PostgreSQL shape instead; their boundary
logic is covered through the Python derivation.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.database.models.contact import ContactSubmission
from app.services.platform_admin.support import (
    SLA_STATES,
    support_ticket_dict,
    support_ticket_sla,
    support_ticket_sla_condition,
)

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


def _row(status: str, created_hours_ago: float, changed_hours_ago=None):
    return SimpleNamespace(
        ticket_status=status,
        created_at=NOW - timedelta(hours=created_hours_ago),
        status_changed_at=(
            None
            if changed_hours_ago is None
            else NOW - timedelta(hours=changed_hours_ago)
        ),
    )


# --------------------------------------------------------------------------- #
# Python derivation
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("status", "created_hours_ago", "changed_hours_ago", "expected"),
    [
        # New tickets are measured against the 24-hour start target.
        ("new", 1, None, "within_target"),
        ("new", 19.9, None, "within_target"),
        ("new", 20, None, "due_soon"),  # exactly 4 hours left
        ("new", 24, None, "due_soon"),  # the deadline instant itself
        ("new", 24.1, None, "breached"),
        # In-progress tickets against the 72-hour resolution target,
        # however late they started (only the latest change is stored).
        ("in_progress", 50, 1, "within_target"),
        ("in_progress", 68, 1, "due_soon"),
        ("in_progress", 72, 1, "due_soon"),
        ("in_progress", 72.1, 1, "breached"),
        # Resolved: receipt to last status change against 72 hours.
        ("resolved", 100, 50, "met"),
        ("resolved", 100, 28, "met"),  # exactly 72 hours
        ("resolved", 100, 27.9, "missed"),
        ("resolved", 10, None, "unknown"),  # no recorded change
    ],
)
def test_sla_state_boundaries(status, created_hours_ago, changed_hours_ago, expected):
    sla = support_ticket_sla(
        _row(status, created_hours_ago, changed_hours_ago), now=NOW
    )
    assert sla["state"] == expected


def test_sla_reports_the_clock_deadline_and_age():
    sla = support_ticket_sla(_row("new", 30), now=NOW)
    assert sla == {
        "state": "breached",
        "target": "start",
        "target_hours": 24,
        "due_at": (NOW - timedelta(hours=6)).isoformat(),
        "age_hours": 30.0,
    }
    resolved = support_ticket_sla(_row("resolved", 100, 50), now=NOW)
    assert resolved["target"] == "resolution"
    assert resolved["target_hours"] == 72
    assert resolved["age_hours"] == 50.0


def test_sla_without_a_receipt_time_is_unknown_not_guessed():
    row = SimpleNamespace(ticket_status="new", created_at=None, status_changed_at=None)
    assert support_ticket_sla(row, now=NOW) == {
        "state": "unknown",
        "target": None,
        "target_hours": None,
        "due_at": None,
        "age_hours": None,
    }


def test_sla_reads_naive_timestamps_as_utc_and_clamps_future_receipts():
    naive = SimpleNamespace(
        ticket_status="new",
        created_at=(NOW - timedelta(hours=30)).replace(tzinfo=None),
        status_changed_at=None,
    )
    assert support_ticket_sla(naive, now=NOW)["state"] == "breached"
    future = _row("new", -2)
    sla = support_ticket_sla(future, now=NOW)
    assert sla["state"] == "within_target"
    assert sla["age_hours"] == 0.0


def test_ticket_dict_carries_the_sla_state():
    ticket = ContactSubmission(
        id=uuid.uuid4(),
        name="Example Visitor",
        email="visitor@example.test",
        company=None,
        message="Please show me a demo.",
        type="demo",
        ticket_status="new",
        created_at=NOW - timedelta(hours=30),
    )
    assert support_ticket_dict(ticket, now=NOW)["sla"]["state"] == "breached"


# --------------------------------------------------------------------------- #
# SQL condition: same boundaries, executed where the dialect allows
# --------------------------------------------------------------------------- #
_CASES = [
    ("new", 1, None),
    ("new", 20, None),
    ("new", 24, None),
    ("new", 25, None),
    ("in_progress", 50, 49),
    ("in_progress", 70, 69),
    ("in_progress", 80, 79),
    ("resolved", 100, 50),
    ("resolved", 200, 100),
    ("resolved", 10, None),
]


def _seeded_session() -> Session:
    engine = create_engine("sqlite://")
    ContactSubmission.__table__.create(engine)
    session = Session(engine)
    for status, created_hours_ago, changed_hours_ago in _CASES:
        session.add(
            ContactSubmission(
                id=uuid.uuid4(),
                name="Example Visitor",
                email="visitor@example.test",
                message="Please show me a demo.",
                type="demo",
                ticket_status=status,
                created_at=NOW - timedelta(hours=created_hours_ago),
                status_changed_at=(
                    None
                    if changed_hours_ago is None
                    else NOW - timedelta(hours=changed_hours_ago)
                ),
            )
        )
    session.commit()
    return session


def test_sql_condition_matches_python_for_open_and_unknown_states():
    session = _seeded_session()
    rows = session.scalars(select(ContactSubmission)).all()
    python_counts = {state: 0 for state in SLA_STATES}
    for row in rows:
        python_counts[support_ticket_sla(row, now=NOW)["state"]] += 1
    for state in ("breached", "due_soon", "within_target", "unknown"):
        sql_count = session.scalar(
            select(func.count())
            .select_from(ContactSubmission)
            .where(support_ticket_sla_condition(state, now=NOW))
        )
        assert sql_count == python_counts[state], state
    # Every seeded ticket lands in exactly one state.
    assert sum(python_counts.values()) == len(_CASES)


@pytest.mark.parametrize(
    ("state", "operator"),
    [("met", "<="), ("missed", ">")],
)
def test_resolved_duration_condition_compiles_for_postgresql(state, operator):
    stmt = select(ContactSubmission.id).where(
        support_ticket_sla_condition(state, now=NOW)
    )
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "ticket_status" in sql
    assert "status_changed_at IS NOT NULL" in sql
    assert f"status_changed_at - contact_submissions.created_at {operator}" in sql


def test_unknown_sla_state_name_is_refused():
    with pytest.raises(ValueError, match="Unknown SLA state"):
        support_ticket_sla_condition("overdue", now=NOW)
