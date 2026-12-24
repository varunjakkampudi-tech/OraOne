"""Emit-site drills for the webhook catalogue events wired to real triggers.

Database-free: each test drives the real transition code with a fake
session and spies on ``webhook_outbox.enqueue`` — the same-session
transactional outbox insert — pinning that the event fires exactly once
on the transition (never on a repeat, refresh, pause or failure where
the catalogue semantics say it must not), with ids/status/counts only.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from app.database.models.crawl_job import CrawlJobStatus
from app.database.models.escalation import Escalation
from app.database.models.sync_job import SyncJobStatus
from app.database.models.webhook import WebhookEventType
from app.database.models.widget import WidgetStatus
from app.database.models.workflow import RunStatus, Workflow, WorkflowRun
from app.services import escalation_service, sync_service, webhook_outbox
from app.services.website_crawler import runner as crawl_runner
from app.services.workflow import runner as workflow_runner

ORG = uuid.uuid4()


@pytest.fixture
def emitted(monkeypatch):
    calls: list[dict] = []

    def fake_enqueue(session, *, organization_id, event, data):
        calls.append(
            {
                "session": session,
                "organization_id": organization_id,
                "event": event,
                "data": data,
            }
        )

    monkeypatch.setattr(webhook_outbox, "enqueue", fake_enqueue)
    return calls


class _Session:
    """Minimal fake: records adds, no-ops flush/commit/refresh."""

    def __init__(self, *, scalar_result=None, get_result=None):
        self.added: list = []
        self.committed = False
        self._scalar_result = scalar_result
        self._get_result = get_result

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        for row in self.added:
            if getattr(row, "id", None) is None:
                row.id = uuid.uuid4()

    async def commit(self):
        self.committed = True

    async def refresh(self, row):
        pass

    async def scalar(self, stmt):
        return self._scalar_result

    async def get(self, model, key):
        return self._get_result

    @asynccontextmanager
    async def begin_nested(self):
        yield


# ── workflow.finished ────────────────────────────────────────────────────


def _workflow_and_run(status=RunStatus.running):
    workflow = Workflow(
        id=uuid.uuid4(),
        organization_id=ORG,
        name="W",
        run_count=0,
        success_count=0,
    )
    run = WorkflowRun(
        id=uuid.uuid4(),
        workflow_id=workflow.id,
        organization_id=ORG,
        status=status,
        steps_total=3,
        steps_completed=2,
        input={},
        output={},
    )
    return workflow, run


@pytest.mark.asyncio
@pytest.mark.parametrize("failed,expected", [(False, "completed"), (True, "failed")])
async def test_workflow_finalize_emits_finished_once(
    emitted, monkeypatch, failed, expected
):
    monkeypatch.setattr(workflow_runner, "_audit_run", lambda *a, **k: None)
    workflow, run = _workflow_and_run()
    session = _Session()
    await workflow_runner._finalize(
        session, workflow, run, {}, failed=failed, error="x" if failed else None
    )
    assert session.committed
    assert len(emitted) == 1
    call = emitted[0]
    assert call["session"] is session
    assert call["organization_id"] == ORG
    assert call["event"] == WebhookEventType.WORKFLOW_FINISHED
    assert call["data"] == {
        "workflow_id": str(workflow.id),
        "run_id": str(run.id),
        "status": expected,
        "steps_completed": 2,
        "steps_total": 3,
    }


@pytest.mark.asyncio
async def test_workflow_finalize_already_terminal_does_not_refire(emitted, monkeypatch):
    monkeypatch.setattr(workflow_runner, "_audit_run", lambda *a, **k: None)
    workflow, run = _workflow_and_run(status=RunStatus.completed)
    await workflow_runner._finalize(
        _Session(), workflow, run, {}, failed=False, error=None
    )
    assert emitted == []


@pytest.mark.asyncio
async def test_mark_run_failed_emits_but_keeps_terminal_outcome(emitted):
    _workflow, run = _workflow_and_run()
    session = _Session(get_result=run)
    await workflow_runner._mark_run_failed(session, run.id, "boom")
    assert run.status == RunStatus.failed
    assert [c["data"]["status"] for c in emitted] == ["failed"]

    # A crash after the terminal commit must not flip or refire the run.
    _workflow, done = _workflow_and_run(status=RunStatus.completed)
    await workflow_runner._mark_run_failed(_Session(get_result=done), done.id, "x")
    assert done.status == RunStatus.completed
    assert len(emitted) == 1


# ── website.crawled ──────────────────────────────────────────────────────


class _CrawlSession(_Session):
    def __init__(self, website, prior_status):
        super().__init__(get_result=website)
        self._prior_status = prior_status

    async def scalar(self, stmt):
        # Prior job status read vs. live page count.
        if "crawl_jobs" in str(stmt):
            return self._prior_status
        return 4

    async def scalars(self, stmt):
        return SimpleNamespace(all=lambda: [])

    async def execute(self, stmt):
        pass


def _crawl_setup(monkeypatch, *, control, prior_status):
    async def noop(*args, **kwargs):
        return 0

    monkeypatch.setattr(crawl_runner, "_flush_counts", noop)
    monkeypatch.setattr(crawl_runner, "_mark_deleted_pages", noop)
    monkeypatch.setattr(crawl_runner.crawler_queue, "pending_count", noop)
    website = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=ORG,
        status="crawling",
        pages_count=0,
        crawl_frequency="daily",
        last_crawled_at=None,
        next_crawl_at=None,
    )
    engine = SimpleNamespace(website_id=website.id, control=control, chunks_total=7)
    return website, engine, _CrawlSession(website, prior_status)


@pytest.mark.asyncio
async def test_crawl_completed_emits_website_crawled(emitted, monkeypatch):
    website, engine, session = _crawl_setup(
        monkeypatch,
        control=CrawlJobStatus.crawling,
        prior_status=CrawlJobStatus.crawling,
    )
    job_id = uuid.uuid4()
    await crawl_runner._finalize(session, job_id, engine)
    assert session.committed
    assert len(emitted) == 1
    assert emitted[0]["event"] == WebhookEventType.WEBSITE_CRAWLED
    assert emitted[0]["organization_id"] == ORG
    assert emitted[0]["data"] == {
        "website_id": str(website.id),
        "crawl_job_id": str(job_id),
        "status": "completed",
        "pages_count": 4,
        "chunks_created": 7,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "control,prior",
    [
        (CrawlJobStatus.cancelled, CrawlJobStatus.crawling),
        (CrawlJobStatus.paused, CrawlJobStatus.crawling),
        # Re-finalising an already-completed job must not refire.
        (CrawlJobStatus.crawling, CrawlJobStatus.completed),
    ],
)
async def test_crawl_non_completed_transition_does_not_emit(
    emitted, monkeypatch, control, prior
):
    _website, engine, session = _crawl_setup(
        monkeypatch, control=control, prior_status=prior
    )
    await crawl_runner._finalize(session, uuid.uuid4(), engine)
    assert emitted == []


# ── widget.installed ─────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "prior,publish,expected",
    [
        (WidgetStatus.draft, True, 1),
        (WidgetStatus.paused, True, 1),
        (WidgetStatus.published, True, 0),  # re-publish: no transition
        (WidgetStatus.published, False, 0),  # unpublish
    ],
)
async def test_publish_widget_emits_only_on_publish_transition(
    emitted, monkeypatch, prior, publish, expected
):
    from app.api.widgets import routes as widget_routes
    from app.middleware.org_context import OrgContext

    widget = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=ORG,
        agent_id=None,
        status=prior,
        published_at=None,
    )

    async def mine(session, *, widget_id, organization_id):
        return widget

    async def fake_read(session, widget):
        return SimpleNamespace(status=widget.status)

    monkeypatch.setattr(widget_routes, "_widget_for_org", mine)
    monkeypatch.setattr(widget_routes, "_read", fake_read)
    ctx = OrgContext(
        user_id=uuid.uuid4(),
        auth_subject="s",
        organization_id=ORG,
        membership_role="owner",
    )
    await widget_routes.publish_widget(
        widget.id, publish=publish, ctx=ctx, session=_Session()
    )
    assert len(emitted) == expected
    if expected:
        assert emitted[0]["event"] == WebhookEventType.WIDGET_INSTALLED
        assert emitted[0]["data"] == {
            "widget_id": str(widget.id),
            "agent_id": None,
            "status": "published",
        }


# ── widget.escalation ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_new_escalation_emits_without_contact_details(emitted):
    session = _Session(scalar_result=None)
    row, created = await escalation_service.create_escalation_outcome(
        session,
        organization_id=ORG,
        project_id=uuid.uuid4(),
        channel="widget",
        question="Where is my order?",
        conversation_id=uuid.uuid4(),
        name="A Visitor",
        email="visitor@example.com",
        phone="+919999999999",
    )
    assert created
    assert len(emitted) == 1
    call = emitted[0]
    assert call["session"] is session
    assert call["event"] == WebhookEventType.WIDGET_ESCALATION
    assert call["data"]["escalation_id"] == str(row.id)
    assert call["data"]["channel"] == "widget"
    assert call["data"]["status"] == "open"
    assert call["data"]["has_contact"] is True
    # No question text or contact details in the payload.
    assert set(call["data"]) == {
        "escalation_id",
        "project_id",
        "conversation_id",
        "widget_session_id",
        "channel",
        "status",
        "has_contact",
    }


@pytest.mark.asyncio
async def test_repeat_escalation_refresh_does_not_emit(emitted):
    existing = Escalation(
        id=uuid.uuid4(),
        organization_id=ORG,
        project_id=uuid.uuid4(),
        channel="widget",
        question="old",
        status="open",
    )
    session = _Session(scalar_result=existing)
    row, created = await escalation_service.create_escalation_outcome(
        session,
        organization_id=ORG,
        project_id=existing.project_id,
        channel="widget",
        question="still waiting",
        conversation_id=uuid.uuid4(),
    )
    assert not created
    assert row is existing
    assert emitted == []


# ── integration.synced ───────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "prior,expected",
    [(SyncJobStatus.running, 1), (SyncJobStatus.completed, 0)],
)
async def test_complete_sync_emits_only_on_transition(emitted, prior, expected):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        status=prior,
        finished_at=None,
        documents_synced=0,
        documents_deleted=0,
    )
    integration = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=ORG,
        provider="google_drive",
        status="syncing",
        last_synced_at=None,
        last_error="old",
    )
    session = _Session()
    await sync_service._complete_sync(
        session, job, integration, documents_synced=5, documents_deleted=1
    )
    assert session.committed
    assert job.status == SyncJobStatus.completed
    assert len(emitted) == expected
    if expected:
        assert emitted[0]["event"] == WebhookEventType.INTEGRATION_SYNCED
        assert emitted[0]["data"] == {
            "integration_id": str(integration.id),
            "sync_job_id": str(job.id),
            "provider": "google_drive",
            "status": "completed",
            "documents_synced": 5,
            "documents_deleted": 1,
        }
