"""Automation run drill-down (Super Admin section 13).

The queries run for real against in-memory SQLite copies of the
organization, workflow, run and run-step tables behind the async
session interface. The drill-down is read-only and payload-free: run
and step inputs, outputs and step configuration are customer content
and must never appear in the admin payload, an unreadable store must
not read as an empty one, and a missing run is a 404 while an
unreadable store is a 503.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    return "JSON"


from app.database.models.organization import Organization, OrgPlan
from app.database.models.workflow import (
    RunStatus,
    RunStepStatus,
    StepType,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
    WorkflowStatus,
    WorkflowTrigger,
)
from app.services.platform_admin.automation_runs import (
    AutomationRunUnavailable,
    get_automation_run,
    list_automation_runs,
)

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
ADMIN_ID = uuid.uuid4()
SECRET_PAYLOAD = "customer-payload-must-not-leak"


class _SqliteBackedSession:
    """Async facade over a sync SQLite session so the SQL really runs."""

    def __init__(self, rows=()):
        engine = create_engine("sqlite://")
        for model in (Organization, Workflow, WorkflowRun, WorkflowRunStep):
            model.__table__.create(engine)
        self._session = Session(engine)
        self._session.add_all(rows)
        self._session.commit()
        self.info: dict = {}

    async def execute(self, stmt):
        return self._session.execute(stmt)

    async def scalar(self, stmt):
        return self._session.scalar(stmt)


class _UnreadableSession:
    """Every read fails, as when the workflow store cannot be read."""

    info: dict = {}

    async def execute(self, stmt):
        raise RuntimeError("store unavailable")

    async def scalar(self, stmt):
        raise RuntimeError("store unavailable")


def _org(name: str = "Example Clinics") -> Organization:
    return Organization(
        id=uuid.uuid4(),
        name=name,
        slug=f"org-{uuid.uuid4().hex[:8]}",
        plan=OrgPlan.free,
        owner_user_id=uuid.uuid4(),
        settings={},
        created_at=NOW,
        updated_at=NOW,
    )


def _workflow(
    org: Organization, *, deleted: bool = False, name: str = "Lead follow-up"
) -> Workflow:
    return Workflow(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=name,
        status=WorkflowStatus.active,
        trigger_type=WorkflowTrigger.event,
        trigger_config={"secret": SECRET_PAYLOAD},
        run_count=2,
        success_count=1,
        created_at=NOW,
        updated_at=NOW,
        deleted_at=NOW if deleted else None,
    )


def _run(
    org: Organization,
    workflow: Workflow,
    *,
    status: RunStatus,
    created: datetime,
    started: datetime | None = None,
    finished: datetime | None = None,
    error: str | None = None,
) -> WorkflowRun:
    return WorkflowRun(
        id=uuid.uuid4(),
        workflow_id=workflow.id,
        organization_id=org.id,
        status=status,
        trigger=WorkflowTrigger.event,
        triggered_by=uuid.uuid4(),
        input={"message": SECRET_PAYLOAD},
        output={"reply": SECRET_PAYLOAD},
        error_message=error,
        steps_total=2,
        steps_completed=1,
        started_at=started,
        finished_at=finished,
        created_at=created,
        updated_at=created,
    )


def _step(
    org: Organization,
    run: WorkflowRun,
    *,
    order: int,
    status: RunStepStatus,
    started: datetime | None = None,
    finished: datetime | None = None,
    error: str | None = None,
) -> WorkflowRunStep:
    return WorkflowRunStep(
        id=uuid.uuid4(),
        run_id=run.id,
        organization_id=org.id,
        order_index=order,
        type=StepType.ai_prompt,
        name=f"Step {order}",
        status=status,
        config={"prompt": SECRET_PAYLOAD},
        input={"message": SECRET_PAYLOAD},
        output={"reply": SECRET_PAYLOAD},
        error_message=error,
        started_at=started,
        finished_at=finished,
        created_at=NOW,
        updated_at=NOW,
    )


def _seeded() -> tuple[_SqliteBackedSession, WorkflowRun, WorkflowRun]:
    org = _org()
    other_org = _org("Second Practice")
    workflow = _workflow(org)
    deleted_workflow = _workflow(other_org, deleted=True, name="Retired flow")
    failed = _run(
        org,
        workflow,
        status=RunStatus.failed,
        created=NOW - timedelta(hours=1),
        started=NOW - timedelta(hours=1),
        finished=NOW - timedelta(hours=1) + timedelta(seconds=90),
        error="x" * 600,
    )
    queued = _run(
        other_org,
        deleted_workflow,
        status=RunStatus.queued,
        created=NOW - timedelta(minutes=5),
    )
    rows = [
        org,
        other_org,
        workflow,
        deleted_workflow,
        failed,
        queued,
        # Inserted out of order: the timeline must sort by order_index.
        _step(
            org,
            failed,
            order=1,
            status=RunStepStatus.failed,
            started=NOW - timedelta(hours=1) + timedelta(seconds=30),
            finished=NOW - timedelta(hours=1) + timedelta(seconds=90),
            error="Model call failed.",
        ),
        _step(
            org,
            failed,
            order=0,
            status=RunStepStatus.completed,
            started=NOW - timedelta(hours=1),
            finished=NOW - timedelta(hours=1) + timedelta(seconds=30),
        ),
    ]
    return _SqliteBackedSession(rows), failed, queued


async def test_run_list_is_newest_first_with_counts_and_no_payloads():
    session, failed, queued = _seeded()
    result = await list_automation_runs(session, now=NOW)

    assert result["available"] is True
    assert result["total"] == 2
    assert [item["id"] for item in result["items"]] == [str(queued.id), str(failed.id)]
    assert result["counts_by_status"] == [
        {"key": "queued", "count": 1},
        {"key": "failed", "count": 1},
    ]

    newest = result["items"][0]
    assert newest["workflow_name"] == "Retired flow"
    assert newest["workflow_deleted"] is True
    assert newest["organization_name"] == "Second Practice"
    # Queued and never started: no invented duration.
    assert newest["started_at"] is None
    assert newest["duration_seconds"] is None

    oldest = result["items"][1]
    assert oldest["duration_seconds"] == 90.0
    # Recorded error text is truncated to the stated limit.
    assert oldest["error_message"] == "x" * 500 + "…"
    assert "not shown in the admin console" in result["note"]
    assert "pausing a customer workflow" in result["note"]
    assert SECRET_PAYLOAD not in str(result)


async def test_run_list_status_filter_and_paging():
    session, failed, _queued = _seeded()

    filtered = await list_automation_runs(session, status_filter="failed", now=NOW)
    assert filtered["total"] == 1
    assert [item["id"] for item in filtered["items"]] == [str(failed.id)]
    # Counts still describe the whole store, not the filter.
    assert {row["key"]: row["count"] for row in filtered["counts_by_status"]} == {
        "queued": 1,
        "failed": 1,
    }

    page = await list_automation_runs(session, limit=1, offset=1, now=NOW)
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [str(failed.id)]

    clamped = await list_automation_runs(session, limit=10_000, offset=-5, now=NOW)
    assert clamped["limit"] == 100
    assert clamped["offset"] == 0


async def test_empty_store_is_honest_and_unreadable_is_not_empty():
    empty = await list_automation_runs(_SqliteBackedSession(), now=NOW)
    assert empty["available"] is True
    assert empty["items"] == []
    assert empty["total"] == 0
    assert empty["counts_by_status"] == []

    unreadable = await list_automation_runs(_UnreadableSession(), now=NOW)  # type: ignore[arg-type]
    assert unreadable["available"] is False
    assert unreadable["items"] == []
    assert unreadable["total"] is None
    assert "not evidence that no runs exist" in unreadable["note"]


async def test_run_detail_shows_step_timeline_without_payloads():
    session, failed, _queued = _seeded()
    detail = await get_automation_run(session, failed.id, now=NOW)

    assert detail is not None
    assert detail["run"]["id"] == str(failed.id)
    assert detail["run"]["status"] == "failed"
    assert detail["steps_recorded"] == 2
    assert detail["steps_truncated"] is False
    assert [
        (step["order_index"], step["status"], step["duration_seconds"])
        for step in detail["steps"]
    ] == [(0, "completed", 30.0), (1, "failed", 60.0)]
    assert detail["steps"][1]["error_message"] == "Model call failed."
    assert SECRET_PAYLOAD not in str(detail)


async def test_run_detail_missing_and_unreadable_are_distinct():
    session, _failed, _queued = _seeded()
    assert await get_automation_run(session, uuid.uuid4(), now=NOW) is None

    with pytest.raises(AutomationRunUnavailable):
        await get_automation_run(_UnreadableSession(), uuid.uuid4(), now=NOW)  # type: ignore[arg-type]


def test_automation_run_routes_are_platform_admin_gated():
    from app.api.super_admin.deps import get_platform_admin
    from app.api.super_admin.operations import router

    for path in (
        "/api/super-admin/automation/runs",
        "/api/super-admin/automation/runs/{run_id}",
    ):
        matches = [
            r
            for r in router.routes
            if getattr(r, "path", "") == path and "GET" in r.methods
        ]
        assert len(matches) == 1, path
        calls = [d.call for d in matches[0].dependant.dependencies]
        assert get_platform_admin in calls, path


async def test_automation_run_routes_audit_reads_and_map_errors():
    from app.api.super_admin.deps import PlatformAdminContext
    from app.api.super_admin.operations import (
        get_automation_run_detail,
        get_automation_runs,
    )
    from app.database.models.user import UserRole
    from app.services import audit as audit_service

    admin = PlatformAdminContext(
        user_id=ADMIN_ID,
        auth_subject="admin-subject",
        email="admin@example.test",
        full_name="Platform Admin",
        role=UserRole.admin,
    )
    session, failed, _queued = _seeded()

    audit_service._PENDING.clear()
    listed = await get_automation_runs(
        status_filter="failed", limit=25, offset=0, admin=admin, db=session
    )
    assert listed["total"] == 1
    detail = await get_automation_run_detail(failed.id, admin=admin, db=session)
    assert detail["run"]["id"] == str(failed.id)

    with pytest.raises(HTTPException) as missing:
        await get_automation_run_detail(uuid.uuid4(), admin=admin, db=session)
    assert missing.value.status_code == 404

    with pytest.raises(HTTPException) as unavailable:
        await get_automation_run_detail(
            failed.id,
            admin=admin,
            db=_UnreadableSession(),  # type: ignore[arg-type]
        )
    assert unavailable.value.status_code == 503

    records = list(audit_service._PENDING)
    assert [(r["action"], r["resource"]) for r in records] == [
        ("read", "platform_automation_runs"),
        ("read", "platform_automation_run"),
        ("read", "platform_automation_run"),
        ("read", "platform_automation_run"),
    ]
    assert records[0]["meta"]["status"] == "failed"
    assert records[1]["meta"]["found"] is True
    assert records[2]["meta"]["found"] is False
    assert records[3]["meta"]["unavailable"] is True
    assert all(r["user_id"] == str(ADMIN_ID) for r in records)
