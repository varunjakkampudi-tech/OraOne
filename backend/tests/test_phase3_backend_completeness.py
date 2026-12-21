"""Phase 3 backend completeness: citations, notifications, Meta batch
webhooks, stuck-job sweep, pagination/search consistency, free-beta quotas.

No database and no live mail/AI: sessions and providers are fakes/recorders.
"""

from __future__ import annotations

import hashlib
import hmac
import inspect
import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.omnichannel import routes as omni_routes
from app.api.v2.routes import _message_out
from app.database.models.crawl_job import CrawlJobStatus
from app.database.models.document import DocumentStatus
from app.database.models.integration import IntegrationStatus
from app.database.models.sync_job import SyncJobStatus
from app.database.models.website import WebsiteStatus
from app.services import email_service, notifications, stuck_jobs, usage_service
from app.services.usage_service import (
    metering as usage_metering,
    reservations as usage_reservations,
)
from app.services.channels import adapters
from app.services.search_terms import ilike, like_pattern

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
APP_SECRET = "test-app-secret"


# ───────────────────────── Meta batch parsing ─────────────────────────


def _wa_message(sender, text, mid, msg_type="text"):
    return {
        "from": sender,
        "id": mid,
        "type": msg_type,
        "text": {"body": text},
    }


def _wa_batch():
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": "1001"},
                            "contacts": [
                                {"profile": {"name": "Ada"}, "wa_id": "111"},
                                {"profile": {"name": "Ben"}, "wa_id": "222"},
                            ],
                            "messages": [
                                _wa_message("111", "First", "wamid.1"),
                                _wa_message("222", "", "wamid.img", "image"),
                                _wa_message("222", "Second", "wamid.2"),
                            ],
                        },
                    },
                    # Status-only change must not abort the batch.
                    {"field": "messages", "value": {"statuses": [{"status": "read"}]}},
                ],
            },
            {
                "id": "waba-2",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": "2002"},
                            "contacts": [{"profile": {"name": "Cid"}, "wa_id": "333"}],
                            "messages": [_wa_message("333", "Third", "wamid.3")],
                        },
                    }
                ],
            },
        ],
    }


def test_whatsapp_parse_all_processes_every_entry_and_message():
    batch = adapters.MetaWhatsAppAdapter().parse_all(
        form={}, json=_wa_batch(), headers={}, params={}
    )
    assert [m.text for m in batch] == ["First", "Second", "Third"]
    assert [m.name for m in batch] == ["Ada", "Ben", "Cid"]
    assert [m.to_address for m in batch] == ["1001", "1001", "2002"]
    assert [m.provider_message_id for m in batch] == [
        "meta:wamid.1",
        "meta:wamid.2",
        "meta:wamid.3",
    ]
    # parse() stays the first message for single-message callers.
    first = adapters.MetaWhatsAppAdapter().parse(
        form={}, json=_wa_batch(), headers={}, params={}
    )
    assert first.text == "First"


def test_instagram_parse_all_processes_every_entry_and_skips_echoes():
    def event(sender, text, mid, echo=False):
        message = {"mid": mid, "text": text}
        if echo:
            message["is_echo"] = True
        return {
            "sender": {"id": sender},
            "recipient": {"id": "ig-account"},
            "message": message,
        }

    payload = {
        "object": "instagram",
        "entry": [
            {"messaging": [event("s1", "One", "m1"), event("s1", "echo", "m2", True)]},
            {"messaging": [event("s2", "Two", "m3")]},
        ],
    }
    batch = adapters.MetaInstagramAdapter().parse_all(
        form={}, json=payload, headers={}, params={}
    )
    assert [(m.text, m.reply_to) for m in batch] == [("One", "s1"), ("Two", "s2")]


class _FakeDb:
    info: dict = {}

    async def execute(self, *args, **kwargs):
        return None

    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


def _meta_client(monkeypatch, handle):
    monkeypatch.setattr(
        omni_routes,
        "get_channels_config",
        lambda: SimpleNamespace(meta_whatsapp_app_secret=APP_SECRET),
    )
    binding = SimpleNamespace(
        organization_id=uuid.uuid4(), agent_id=uuid.uuid4(), project_id=None
    )

    async def resolve(_db, _parsed):
        return binding

    monkeypatch.setattr(omni_routes, "_resolve_binding", resolve)
    monkeypatch.setattr(omni_routes.omnichannel_service, "handle_inbound", handle)
    sent = []

    async def fake_send(self, *, binding, parsed, text):
        sent.append((parsed.reply_to, text))
        return True

    monkeypatch.setattr(adapters.MetaWhatsAppAdapter, "send", fake_send)
    app = FastAPI()
    app.include_router(omni_routes.router)
    fake_db = _FakeDb()

    async def get_db():
        yield fake_db

    from app.database.session import get_db as real_get_db

    app.dependency_overrides[real_get_db] = get_db
    return TestClient(app), sent, fake_db


def _post_meta(client, payload):
    body = json.dumps(payload).encode()
    signature = (
        "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    )
    return client.post(
        "/api/channels/meta/inbound",
        content=body,
        headers={"content-type": "application/json", "x-hub-signature-256": signature},
    )


def test_meta_webhook_handles_and_replies_to_whole_batch(monkeypatch):
    async def handle(_db, msg):
        return SimpleNamespace(
            handled=True, text=f"Re: {msg.text}", conversation_id=None
        )

    client, sent, fake_db = _meta_client(monkeypatch, handle)
    response = _post_meta(client, _wa_batch())
    assert response.status_code == 200
    assert sent == [("111", "Re: First"), ("222", "Re: Second"), ("333", "Re: Third")]
    assert fake_db.commits == 3  # one commit per message


def test_meta_webhook_failure_is_isolated_and_asks_for_redelivery(monkeypatch):
    async def handle(_db, msg):
        if msg.text == "Second":
            raise RuntimeError("boom")
        return SimpleNamespace(handled=True, text=f"Re: {msg.text}")

    client, sent, fake_db = _meta_client(monkeypatch, handle)
    response = _post_meta(client, _wa_batch())
    # 503 so Meta redelivers; receipts dedupe First/Third on the retry.
    assert response.status_code == 503
    assert sent == [("111", "Re: First"), ("333", "Re: Third")]
    assert fake_db.rollbacks == 1


# ───────────────────────── citations ─────────────────────────


def test_inbox_message_payload_carries_citations_from_metadata():
    message = SimpleNamespace(
        id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        sender=SimpleNamespace(value="agent"),
        message="Answer [1]",
        audio_url=None,
        created_at=NOW,
        token_count=10,
        metadata_={
            "model": "m",
            "sources": [{"title": "Guide", "page": 2, "score": 0.9}],
        },
    )
    out = _message_out(message)
    assert out.citations == [{"title": "Guide", "page": 2, "score": 0.9}]


@pytest.mark.asyncio
async def test_omnichannel_reply_and_stored_message_carry_sources(monkeypatch):
    from app.services import omnichannel_service as omni

    sources = [{"title": "Guide", "page": 1, "score": 0.8}]
    added = []

    class Session:
        info: dict = {}

        async def execute(self, *args, **kwargs):
            return None

        async def scalar(self, _q):
            return None  # no agent row -> persona defaults

        def add(self, row):
            added.append(row)

        async def flush(self):
            return None

    async def fake_answer(*_a, **_k):
        return {
            "answer": "From the guide [1].",
            "sources": sources,
            "grounded": True,
            "confidence": 0.8,
            "generated": True,
            "handoff": False,
            "model": "m",
        }

    async def fake_profile(*_a, **_k):
        return SimpleNamespace(id=uuid.uuid4())

    async def fake_thread(*_a, **_k):
        return SimpleNamespace(id=uuid.uuid4(), last_message_at=None)

    async def fake_resolve(_s, _org, project_id):
        return project_id or uuid.uuid4()

    async def fake_fire(*_a, **_k):
        return None

    monkeypatch.setattr(omni, "answer_query", fake_answer)
    monkeypatch.setattr(omni.visitor_service, "upsert_profile", fake_profile)
    monkeypatch.setattr(omni.visitor_service, "link_conversation", lambda *a, **k: None)
    monkeypatch.setattr(
        omni.visitor_service, "build_memory_digest", lambda *a, **k: None
    )
    monkeypatch.setattr(omni.visitor_service, "append_memory", lambda *a, **k: None)
    monkeypatch.setattr(omni, "_find_or_create_thread", fake_thread)
    monkeypatch.setattr(omni, "resolve_project_id", fake_resolve)
    monkeypatch.setattr(omni.workflow_triggers, "fire_message_received", fake_fire)

    reply = await omni.handle_inbound(
        Session(),
        omni.InboundMessage(
            channel="whatsapp",
            organization_id=uuid.uuid4(),
            agent_id=uuid.uuid4(),
            text="Question?",
            phone="111",
        ),
    )
    assert reply.sources == sources
    agent_messages = [row for row in added if getattr(row, "metadata_", None)]
    assert agent_messages[-1].metadata_["sources"] == sources


@pytest.mark.asyncio
async def test_widget_answer_persists_sources_for_inbox_and_restore(monkeypatch):
    from app.api.widgets import public_chat as widget_public
    from app.database.models.agent import AgentStatus

    sources = [{"type": "document", "title": "Guide", "page": 3, "score": 0.7}]
    conversation = SimpleNamespace(id=uuid.uuid4(), last_message_at=None)
    agent_row = SimpleNamespace(status=AgentStatus.active, config=None, model="m")
    added = []

    class Session:
        info: dict = {}

        async def execute(self, *args, **kwargs):
            return None

        async def scalar(self, _q):
            return agent_row

        async def get(self, _model, _id):
            return conversation

        def add(self, row):
            added.append(row)

        async def flush(self):
            return None

    async def fake_reserve(*_a, **_k):
        return True

    async def fake_agent_id(*_a, **_k):
        return uuid.uuid4()

    async def fake_answer(*_a, **_k):
        return {
            "answer": "From the guide [1].",
            "sources": sources,
            "confidence": 0.7,
            "related_questions": [],
            "grounded": True,
            "generated": True,
            "handoff": False,
            "model": "m",
        }

    async def fake_profile(*_a, **_k):
        return SimpleNamespace(id=uuid.uuid4())

    async def fake_resolve(_s, _org, project_id):
        return project_id or uuid.uuid4()

    async def fake_log(*_a, **_k):
        return None

    monkeypatch.setattr(
        widget_public.widget_service, "reserve_widget_daily_message", fake_reserve
    )
    monkeypatch.setattr(widget_public.widget_service, "resolve_agent_id", fake_agent_id)
    monkeypatch.setattr(widget_public.widget_service, "log_event", fake_log)
    monkeypatch.setattr(widget_public, "answer_query", fake_answer)
    monkeypatch.setattr(widget_public.visitor_service, "upsert_profile", fake_profile)
    monkeypatch.setattr(
        widget_public.visitor_service, "link_conversation", lambda *a, **k: None
    )
    monkeypatch.setattr(
        widget_public.visitor_service, "build_memory_digest", lambda *a, **k: None
    )
    monkeypatch.setattr(
        widget_public.visitor_service, "append_memory", lambda *a, **k: None
    )
    monkeypatch.setattr("app.services.project_scope.resolve_project_id", fake_resolve)

    widget = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        project_id=None,
        knowledge_base_id=None,
        agent_id=None,
    )
    ws = SimpleNamespace(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        visitor_id="v1",
        user_context={},
        message_count=0,
        last_active_at=None,
    )
    out = await widget_public._persist_and_answer(Session(), widget, ws, "Question?")
    assert out["sources"][0]["title"] == "Guide"
    answer_rows = [row for row in added if getattr(row, "metadata_", None)]
    assert answer_rows[-1].metadata_["sources"] == out["sources"]


# ───────────────────────── notifications ─────────────────────────


class _NotifySession:
    def __init__(self, recipients):
        self._recipients = recipients
        self.commits = 0

    async def execute(self, _q):
        return SimpleNamespace(all=lambda: [(email,) for email in self._recipients])

    async def commit(self):
        self.commits += 1


def _lead(**overrides):
    base = {
        "id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "name": "Ada",
        "email": "ada@example.com",
        "phone": None,
        "company": None,
        "intent": None,
        "message": "Please send pricing.",
        "source": "widget",
        "extra": {},
    }
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_lead_notification_emails_admins_once(monkeypatch):
    sent = []
    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: True
    )
    monkeypatch.setattr(
        notifications.email_service,
        "send_email",
        lambda **kw: sent.append(kw) or True,
    )
    lead = _lead()
    session = _NotifySession(["owner@example.com", "admin@example.com"])
    counts = await notifications.notify_lead_captured(session, lead)
    assert counts["sent"] == 2
    assert {call["to"] for call in sent} == {"owner@example.com", "admin@example.com"}
    assert all(call["template"] == "lead_alert.html" for call in sent)
    assert lead.extra["owner_notified_addresses"] == [
        "admin@example.com",
        "owner@example.com",
    ]
    # Repeat capture of the same lead does not re-email.
    counts = await notifications.notify_lead_captured(session, lead)
    assert counts == {"sent": 0, "failed": 0, "skipped": 1, "no_recipients": 0}
    assert len(sent) == 2


@pytest.mark.asyncio
async def test_lead_notification_honest_noop_without_mail_or_contact(monkeypatch):
    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: False
    )
    counts = await notifications.notify_lead_captured(
        _NotifySession(["owner@example.com"]), _lead()
    )
    assert counts["skipped"] == 1 and counts["sent"] == 0

    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: True
    )
    counts = await notifications.notify_lead_captured(
        _NotifySession(["owner@example.com"]), _lead(email=None, phone=None)
    )
    assert counts["skipped"] == 1

    counts = await notifications.notify_lead_captured(_NotifySession([]), _lead())
    assert counts["no_recipients"] == 1


@pytest.mark.asyncio
async def test_contact_notification_paths(monkeypatch):
    kwargs = {
        "submission_id": uuid.uuid4(),
        "name": "Ada",
        "email": "ada@example.com",
        "company": None,
        "message": "Hello",
        "type_": "demo",
    }
    monkeypatch.delenv("SUPPORT_NOTIFICATION_EMAIL", raising=False)
    counts = await notifications.notify_contact_submission(**kwargs)
    assert counts["no_recipients"] == 1 and counts["sent"] == 0

    monkeypatch.setenv("SUPPORT_NOTIFICATION_EMAIL", "support@example.com")
    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: False
    )
    counts = await notifications.notify_contact_submission(**kwargs)
    assert counts["skipped"] == 1 and counts["sent"] == 0

    sent = []
    monkeypatch.setattr(
        notifications.email_service, "delivery_configured", lambda: True
    )
    monkeypatch.setattr(
        notifications.email_service,
        "send_email",
        lambda **kw: sent.append(kw) or True,
    )
    counts = await notifications.notify_contact_submission(**kwargs)
    assert counts["sent"] == 1
    assert sent[0]["to"] == "support@example.com"
    assert sent[0]["template"] == "contact_alert.html"


def test_contact_route_stores_and_schedules_notification(monkeypatch):
    from app.api.contact.routes import register_contact_routes

    notified = []

    async def fake_notify(**kwargs):
        notified.append(kwargs)
        return {"sent": 1}

    monkeypatch.setattr(notifications, "notify_contact_submission", fake_notify)

    class Session:
        info: dict = {}

        async def execute(self, _stmt):
            # Accept RLS set_config stamps.
            return None

        def add(self, row):
            row.id = uuid.uuid4()

        async def commit(self):
            return None

    async def get_db():
        yield Session()

    app = FastAPI()
    register_contact_routes(app, get_db)
    client = TestClient(app)
    response = client.post(
        "/contact",
        json={"name": "Ada", "email": "ada@example.com", "message": "Hi"},
    )
    assert response.status_code == 200
    assert len(notified) == 1
    assert notified[0]["email"] == "ada@example.com"


def test_generic_email_uses_resend_then_reports_failure_honestly(monkeypatch):
    from app.core.config import settings

    calls = []
    monkeypatch.setattr(settings, "resend_api_key", "test-key")
    monkeypatch.setattr(
        email_service.resend_client,
        "send",
        lambda **kw: calls.append(kw) or True,
    )
    monkeypatch.delenv("SMTP_HOST", raising=False)
    ok = email_service.send_email(
        to="owner@example.com",
        subject="New lead",
        template="lead_alert.html",
        context={"source": "widget", "contact": "Ada", "message": "Hi"},
        idempotency_key="lead:1:owner@example.com",
    )
    assert ok is True
    assert calls[0]["idempotency_key"] == "lead:1:owner@example.com"
    assert "Ada" in calls[0]["text"]

    monkeypatch.setattr(email_service.resend_client, "send", lambda **kw: False)
    ok = email_service.send_email(
        to="owner@example.com",
        subject="New lead",
        template="lead_alert.html",
        context={"source": "widget", "contact": "Ada", "message": "Hi"},
    )
    assert ok is False  # Resend refused and SMTP is not configured


# ───────────────────────── stuck-job sweep ─────────────────────────


class _SweepSession:
    """Returns queued result lists in call order: documents, crawls, syncs."""

    info: dict = {}

    async def execute(self, *args, **kwargs):
        return None

    def __init__(self, batches, objects=None):
        self._batches = list(batches)
        self._objects = objects or {}
        self.flushed = False

    async def scalars(self, _q):
        rows = self._batches.pop(0)
        return SimpleNamespace(all=lambda: rows)

    async def get(self, _model, row_id):
        return self._objects.get(row_id)

    async def flush(self):
        self.flushed = True


def _doc(status, *, started=None, updated=None, retries=0):
    return SimpleNamespace(
        id=uuid.uuid4(),
        status=status,
        processing_started_at=started,
        processing_completed_at=None,
        processing_error=None,
        updated_at=updated or NOW,
        doc_metadata={"sweep_retries": retries} if retries else {},
        deleted_at=None,
    )


@pytest.mark.asyncio
async def test_sweep_requeues_then_fails_stuck_documents():
    stale = NOW - timedelta(hours=2)
    retryable = _doc(DocumentStatus.processing, started=stale, updated=stale)
    exhausted = _doc(DocumentStatus.processing, started=stale, updated=stale, retries=2)
    fresh = _doc(DocumentStatus.processing, started=NOW, updated=NOW)
    pending_stale = _doc(DocumentStatus.pending, updated=stale)
    session = _SweepSession([[retryable, exhausted, fresh, pending_stale], [], []])
    result = await stuck_jobs.sweep_stuck(session, now=NOW)
    assert result.documents_requeued == [retryable.id, pending_stale.id]
    assert retryable.status == DocumentStatus.pending
    assert retryable.doc_metadata["sweep_retries"] == 1
    assert result.documents_failed == 1
    assert exhausted.status == DocumentStatus.failed
    assert "timed out" in exhausted.processing_error
    assert fresh.status == DocumentStatus.processing


@pytest.mark.asyncio
async def test_sweep_pauses_stale_crawl_and_requeues_queued_crawl():
    stale = NOW - timedelta(hours=2)
    website = SimpleNamespace(status=WebsiteStatus.crawling, error=None)
    active = SimpleNamespace(
        id=uuid.uuid4(),
        website_id=uuid.uuid4(),
        status=CrawlJobStatus.crawling,
        heartbeat_at=stale,
        started_at=stale,
        updated_at=stale,
        created_at=stale,
        error=None,
    )
    queued = SimpleNamespace(
        id=uuid.uuid4(),
        website_id=uuid.uuid4(),
        status=CrawlJobStatus.queued,
        heartbeat_at=None,
        started_at=None,
        updated_at=stale,
        created_at=stale,
        error=None,
    )
    session = _SweepSession([[], [active, queued], []], {active.website_id: website})
    result = await stuck_jobs.sweep_stuck(session, now=NOW)
    assert result.crawls_paused == 1
    assert active.status == CrawlJobStatus.paused
    assert website.status == WebsiteStatus.paused
    assert result.crawls_requeued == [queued.id]
    assert queued.heartbeat_at == NOW  # claim throttles the next sweep


@pytest.mark.asyncio
async def test_sweep_fails_stale_sync_and_requeues_queued_sync():
    stale = NOW - timedelta(hours=3)
    integration = SimpleNamespace(status=IntegrationStatus.syncing, last_error=None)
    running = SimpleNamespace(
        id=uuid.uuid4(),
        integration_id=uuid.uuid4(),
        status=SyncJobStatus.running,
        started_at=stale,
        finished_at=None,
        error_message=None,
        updated_at=stale,
        created_at=stale,
    )
    queued = SimpleNamespace(
        id=uuid.uuid4(),
        integration_id=uuid.uuid4(),
        status=SyncJobStatus.queued,
        started_at=None,
        finished_at=None,
        error_message=None,
        updated_at=stale,
        created_at=stale,
    )
    session = _SweepSession(
        [[], [], [running, queued]], {running.integration_id: integration}
    )
    result = await stuck_jobs.sweep_stuck(session, now=NOW)
    assert result.syncs_failed == 1
    assert running.status == SyncJobStatus.failed
    assert running.finished_at == NOW
    assert integration.status == IntegrationStatus.error
    assert result.syncs_requeued == [(queued.integration_id, queued.id)]


# ───────────────────────── pagination / search ─────────────────────────


def test_search_wildcards_are_literal():
    assert like_pattern(" 100%_done\\ ") == "%100\\%\\_done\\\\%"
    from app.database.models.lead import Lead

    compiled = str(
        ilike(Lead.name, "100%").compile(compile_kwargs={"literal_binds": True})
    )
    assert "ESCAPE" in compiled.upper()
    assert "100\\%" in compiled


def test_list_endpoints_expose_consistent_pagination_and_search():
    from app.api.chat.routes import list_conversations as chat_list
    from app.api.chat.routes import list_messages as chat_messages
    from app.api.knowledge.routes import list_documents, list_knowledge_bases
    from app.api.leads.routes import list_leads
    from app.api.v2.routes import list_conversations as inbox_list
    from app.api.v2.routes import list_messages as inbox_messages

    for fn in (chat_list, inbox_list, list_leads, list_knowledge_bases, list_documents):
        params = inspect.signature(fn).parameters
        assert {"q", "limit", "offset"} <= set(params), fn.__name__
    for fn in (chat_messages, inbox_messages):
        params = inspect.signature(fn).parameters
        assert {"limit", "offset"} <= set(params), fn.__name__


# ───────────────────────── free-beta quotas ─────────────────────────


def test_free_plan_workspace_and_token_limits_are_explicit():
    from app.services import billing_service

    plans = {plan["code"].value: plan for plan in billing_service.PLAN_CATALOGUE}
    assert plans["free"]["limits"]["projects"] == 1
    assert plans["free"]["limits"]["ai_tokens_per_month"] == 250000
    for code in ("starter", "business", "enterprise"):
        assert plans[code]["limits"]["ai_tokens_per_month"] == -1
    assert "projects" in usage_service.RESOURCE_METRICS


def test_ai_token_limit_fails_closed_when_plan_omits_it():
    spec = usage_service.METERED_METRICS["ai_tokens"]
    assert usage_service._metered_limit({}, spec) == 250000
    assert usage_service._metered_limit({"ai_tokens_per_month": -1}, spec) == -1
    assert usage_service._metered_limit({"ai_tokens_per_month": 10}, spec) == 10


@pytest.mark.asyncio
async def test_project_quota_enforced_at_free_limit(monkeypatch):
    async def fake_plan(_session, _org):
        return SimpleNamespace(limits={"projects": 1})

    async def fake_count(_session, _org, _metric, **_kwargs):
        return 1

    monkeypatch.setattr(usage_metering, "_plan_for", fake_plan)
    monkeypatch.setattr(usage_reservations, "_plan_for", fake_plan)
    monkeypatch.setattr(usage_metering, "_resource_count", fake_count)
    with pytest.raises(HTTPException) as excinfo:
        await usage_service.enforce_quota(None, uuid.uuid4(), "projects")
    assert excinfo.value.status_code == 402

    async def fake_count_below(_session, _org, _metric, **_kwargs):
        return 0

    monkeypatch.setattr(usage_metering, "_resource_count", fake_count_below)
    await usage_service.enforce_quota(None, uuid.uuid4(), "projects")
