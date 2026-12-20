"""Endpoint tests for the public-API and website-pages split modules.

Endpoints are called directly with a queue-backed fake session and an
API-key double. RAG/search/analytics collaborators are stubbed and their
inputs asserted; scoping, ownership, response shaping, conversation
persistence and the webhook outbox run for real.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks, HTTPException
from starlette.requests import Request

from app.api.public_api import chat as chat_api
from app.api.public_api import helpers as public_helpers
from app.api.public_api import resources as resources_api
from app.api.websites import pages as pages_api
from app.database.models.agent import AgentStatus, AgentType
from app.database.models.conversation import ConversationChannel, ConversationStatus
from app.database.models.message import MessageSender
from app.middleware.org_context import OrgContext

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
ORG_ID = uuid.uuid4()
PROJECT_ID = uuid.uuid4()
CTX = OrgContext(
    user_id=uuid.uuid4(),
    auth_subject="user-1",
    organization_id=ORG_ID,
    membership_role="owner",
)


class _Scalars:
    def __init__(self, rows) -> None:
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class _ExecuteResult:
    def __init__(self, rows) -> None:
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def scalars(self):
        return _Scalars(self._rows)


class FakeSession:
    def __init__(self, *, scalar=(), scalars=(), execute=(), get=()) -> None:
        self.scalar_queue = list(scalar)
        self.scalars_queue = list(scalars)
        self.execute_queue = list(execute)
        self.get_queue = list(get)
        self.added: list = []
        self.commits = 0
        self.flushes = 0

    def _stamp(self, row) -> None:
        if hasattr(row, "id") and getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        for field in ("created_at", "updated_at"):
            if hasattr(row, field) and getattr(row, field) is None:
                setattr(row, field, NOW)

    def add(self, row) -> None:
        self._stamp(row)
        self.added.append(row)

    def add_all(self, rows) -> None:
        for row in rows:
            self.add(row)

    async def flush(self) -> None:
        self.flushes += 1
        for row in self.added:
            self._stamp(row)

    async def commit(self) -> None:
        self.commits += 1

    async def scalar(self, _stmt):
        value = self.scalar_queue.pop(0) if self.scalar_queue else None
        return value() if callable(value) else value

    async def scalars(self, _stmt):
        rows = self.scalars_queue.pop(0) if self.scalars_queue else []
        return _Scalars(rows)

    async def execute(self, _stmt):
        rows = self.execute_queue.pop(0) if self.execute_queue else []
        return _ExecuteResult(rows)

    async def get(self, _model, _id):
        return self.get_queue.pop(0) if self.get_queue else None


def _key(project_id=PROJECT_ID):
    return SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        project_id=project_id,
        prefix="ora_live_ab",
        scopes=["chat:write", "chat:read"],
    )


def _row(**over):
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        project_id=PROJECT_ID,
        deleted_at=None,
        created_at=NOW,
        updated_at=NOW,
    )
    base.update(over)
    return SimpleNamespace(**base)


# ── public API helpers ───────────────────────────────────────────────────────


def _request(headers: dict) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw})


def test_extract_key_bearer_header_and_missing() -> None:
    assert (
        public_helpers._extract_key(_request({"Authorization": "Bearer abc123"}))
        == "abc123"
    )
    assert public_helpers._extract_key(_request({"X-API-Key": "  xyz  "})) == "xyz"
    # An empty bearer token falls through to the header, then to 401.
    assert (
        public_helpers._extract_key(
            _request({"Authorization": "Bearer ", "X-API-Key": "fallback"})
        )
        == "fallback"
    )
    with pytest.raises(HTTPException) as exc:
        public_helpers._extract_key(_request({}))
    assert exc.value.status_code == 401


async def test_get_api_key_context_and_scope_dependency(monkeypatch) -> None:
    key = _key()
    seen: list = []

    async def authenticate(_session, raw):
        seen.append(("auth", raw))
        return key

    async def enforce_rate_limit(_session, _key):
        seen.append(("rate", None))

    async def touch_last_used(_session, _key):
        seen.append(("touch", None))

    def require_scope(_key, scope):
        seen.append(("scope", scope))

    svc = public_helpers.api_key_service
    monkeypatch.setattr(svc, "authenticate", authenticate)
    monkeypatch.setattr(svc, "enforce_rate_limit", enforce_rate_limit)
    monkeypatch.setattr(svc, "touch_last_used", touch_last_used)
    monkeypatch.setattr(svc, "require_scope", require_scope)

    request = _request({"Authorization": "Bearer secret-key"})
    resolved = await public_helpers.get_api_key_context(request, FakeSession())
    assert resolved is key
    assert request.state.api_ctx["key_prefix"] == "ora_live_ab"
    dep = public_helpers.require_api_scope("chat:write")
    assert await dep(key=key) is key
    assert seen == [
        ("auth", "secret-key"),
        ("rate", None),
        ("touch", None),
        ("scope", "chat:write"),
    ]


def test_scoping_ownership_and_org_wide_guard() -> None:
    from app.database.models.agent import Agent

    assert public_helpers._scoped(Agent, _key(project_id=None)) == []
    assert len(public_helpers._scoped(Agent, _key())) == 1

    owned = _row()
    assert public_helpers._owns(owned, _key()) is True
    assert public_helpers._owns(owned, _key(project_id=None)) is True
    assert public_helpers._owns(_row(project_id=uuid.uuid4()), _key()) is False
    assert public_helpers._owns(_row(organization_id=uuid.uuid4()), _key()) is False
    assert public_helpers._owns(None, _key()) is False

    public_helpers._org_wide_only(_key(project_id=None))
    with pytest.raises(HTTPException) as exc:
        public_helpers._org_wide_only(_key())
    assert exc.value.status_code == 403

    assert public_helpers._iso(None) is None
    assert public_helpers._iso(NOW) == NOW.isoformat()
    assert public_helpers._now().tzinfo is not None


# ── public API: meta / agents / conversations ────────────────────────────────


async def test_ping_reports_key_identity() -> None:
    result = await chat_api.ping(key=_key())
    assert result == {
        "ok": True,
        "organization_id": str(ORG_ID),
        "key_prefix": "ora_live_ab",
        "scopes": ["chat:write", "chat:read"],
    }


async def test_list_agents_v1_shapes_rows_including_null_enums() -> None:
    rows = [
        _row(
            name="Helper",
            description="d",
            type=AgentType.chat,
            status=AgentStatus.active,
            model="m1",
        ),
        _row(name="Legacy", description=None, type=None, status=None, model=None),
    ]
    result = await chat_api.list_agents_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[rows])
    )
    assert result["object"] == "list" and result["count"] == 2
    assert result["data"][0]["type"] == "chat"
    assert result["data"][0]["status"] == "active"
    assert result["data"][0]["created_at"] == NOW.isoformat()
    assert result["data"][1]["type"] is None
    assert result["data"][1]["status"] is None


async def test_resolve_agent_explicit_and_implicit() -> None:
    agent = _row()
    session = FakeSession(get=[agent])
    assert (
        await chat_api._resolve_agent(session, ORG_ID, agent.id, project_id=PROJECT_ID)
        is agent
    )
    # Wrong org / deleted / wrong project / missing all resolve to None.
    for bad in (
        _row(organization_id=uuid.uuid4()),
        _row(deleted_at=NOW),
        _row(project_id=uuid.uuid4()),
        None,
    ):
        session = FakeSession(get=[bad])
        assert (
            await chat_api._resolve_agent(
                session, ORG_ID, uuid.uuid4(), project_id=PROJECT_ID
            )
            is None
        )
    # Implicit: first active agent; project filter optional.
    session = FakeSession(scalars=[[agent]])
    assert await chat_api._resolve_agent(session, ORG_ID, None) is agent
    session = FakeSession(scalars=[[]])
    assert (
        await chat_api._resolve_agent(session, ORG_ID, None, project_id=PROJECT_ID)
        is None
    )
    assert chat_api._estimate_tokens("abcd", "efgh") == 2
    assert chat_api._estimate_tokens("") == 1


def _answer(**over):
    base = dict(
        answer="We ship in two days.",
        sources=[{"title": "Shipping"}],
        confidence=0.9,
        related_questions=["Returns?"],
        grounded=True,
        generated=True,
        model="vendor/model",
        prompt_tokens=100,
        completion_tokens=20,
        total_tokens=120,
        latency_ms=55,
    )
    base.update(over)
    return base


def _patch_answer(monkeypatch, result):
    seen: dict = {}

    async def answer_query(session, message, org_id, **kwargs):
        seen.update(message=message, org_id=org_id, **kwargs)
        return result

    monkeypatch.setattr(chat_api, "answer_query", answer_query)
    return seen


async def test_chat_v1_new_conversation_persists_and_enqueues(monkeypatch) -> None:
    seen = _patch_answer(monkeypatch, _answer())
    agent = _row()
    session = FakeSession(get=[agent])
    payload = public_helpers.ChatRequest(
        message="How fast is shipping?", agent_id=agent.id, top_k=3
    )
    result = await chat_api.chat_v1(payload, key=_key(), session=session)

    assert seen["message"] == "How fast is shipping?"
    assert seen["org_id"] == ORG_ID
    assert seen["project_id"] == PROJECT_ID
    assert seen["top_k"] == 3
    assert result["object"] == "chat.completion"
    assert result["answer"] == "We ship in two days."
    assert result["usage"]["total_tokens"] == 120
    assert result["conversation_id"] is not None

    kinds = [type(row).__name__ for row in session.added]
    assert kinds[0] == "Conversation"
    assert kinds.count("Message") == 2
    # Conversation-created + message-created outbox rows in the same txn.
    assert kinds.count("WebhookOutbox") == 2
    assert session.commits == 1
    conversation = session.added[0]
    assert conversation.extra["usage"]["message_count"] == 2
    assert conversation.extra["usage"]["models"] == ["vendor/model"]
    assert conversation.extra["usage"]["last_latency_ms"] == 55
    agent_msg = [r for r in session.added if type(r).__name__ == "Message"][1]
    assert agent_msg.sender is MessageSender.agent
    assert agent_msg.metadata_["citations"] == [{"title": "Shipping"}]
    assert agent_msg.token_count == 120


async def test_chat_v1_existing_conversation_rolls_usage_up(monkeypatch) -> None:
    _patch_answer(
        monkeypatch, _answer(total_tokens=0, prompt_tokens=10, completion_tokens=5)
    )
    agent = _row()
    conversation = _row(
        agent_id=agent.id,
        channel=ConversationChannel.chat,
        status=ConversationStatus.active,
        title="Earlier",
        started_at=NOW,
        last_message_at=NOW,
        extra={
            "source": "api",
            "usage": {
                "message_count": 4,
                "total_tokens": 200,
                "total_cost_usd": 0.01,
                "models": ["vendor/model"],
            },
        },
    )
    session = FakeSession(get=[agent, conversation])
    payload = public_helpers.ChatRequest(
        message="And returns?", agent_id=agent.id, conversation_id=conversation.id
    )
    result = await chat_api.chat_v1(payload, key=_key(), session=session)
    assert result["conversation_id"] == str(conversation.id)
    usage = conversation.extra["usage"]
    assert usage["message_count"] == 6
    assert usage["total_tokens"] > 200
    assert usage["models"] == ["vendor/model"]  # not duplicated
    # Existing conversation: only the message-created event is enqueued.
    kinds = [type(row).__name__ for row in session.added]
    assert kinds.count("WebhookOutbox") == 1
    assert "Conversation" not in kinds


async def test_chat_v1_foreign_conversation_starts_fresh(monkeypatch) -> None:
    _patch_answer(monkeypatch, _answer())
    agent = _row()
    foreign = _row(organization_id=uuid.uuid4(), extra={})
    session = FakeSession(get=[agent, foreign])
    payload = public_helpers.ChatRequest(
        message="Hi", agent_id=agent.id, conversation_id=foreign.id
    )
    result = await chat_api.chat_v1(payload, key=_key(), session=session)
    assert result["conversation_id"] != str(foreign.id)
    assert any(type(r).__name__ == "Conversation" for r in session.added)


async def test_chat_v1_without_agent_returns_answer_only(monkeypatch) -> None:
    _patch_answer(monkeypatch, _answer())
    session = FakeSession(scalars=[[]])  # no active agent to attach to
    result = await chat_api.chat_v1(
        public_helpers.ChatRequest(message="Hi"), key=_key(), session=session
    )
    assert result["conversation_id"] is None
    assert result["answer"] == "We ship in two days."
    assert session.added == [] and session.commits == 0


async def test_list_and_get_conversations_v1() -> None:
    conv = _row(
        agent_id=uuid.uuid4(),
        channel=ConversationChannel.chat,
        status=ConversationStatus.active,
        title="Shipping?",
        started_at=NOW,
        last_message_at=NOW,
    )
    legacy = _row(
        agent_id=None,
        channel=None,
        status=None,
        title=None,
        started_at=None,
        last_message_at=None,
    )
    result = await chat_api.list_conversations_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[[conv, legacy]])
    )
    assert result["count"] == 2
    assert result["data"][0]["channel"] == "chat"
    assert result["data"][1]["agent_id"] is None
    assert result["data"][1]["started_at"] is None

    msgs = [
        _row(sender=MessageSender.customer, message="Hi", token_count=1),
        _row(sender=None, message="Hello", token_count=None),
    ]
    detail = await chat_api.get_conversation_v1(
        conv.id, key=_key(), session=FakeSession(get=[conv], scalars=[msgs])
    )
    assert detail["title"] == "Shipping?"
    assert detail["messages"][0]["sender"] == "customer"
    assert detail["messages"][1]["sender"] is None

    for bad in (None, _row(organization_id=uuid.uuid4()), _row(deleted_at=NOW)):
        with pytest.raises(HTTPException) as exc:
            await chat_api.get_conversation_v1(
                uuid.uuid4(), key=_key(), session=FakeSession(get=[bad])
            )
        assert exc.value.status_code == 404


# ── public API: resources ────────────────────────────────────────────────────


async def test_list_knowledge_bases_documents_websites_v1() -> None:
    kb = _row(name="Docs", description="d", status=SimpleNamespace(value="ready"))
    result = await resources_api.list_kbs_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[[kb]])
    )
    assert result["data"][0]["status"] == "ready"

    doc = _row(
        knowledge_base_id=kb.id,
        filename="a.pdf",
        file_type="application/pdf",
        file_size=123,
        status=None,
        source="upload",
    )
    result = await resources_api.list_documents_v1(
        knowledge_base_id=kb.id,
        limit=50,
        key=_key(),
        session=FakeSession(scalars=[[doc]]),
    )
    assert result["data"][0]["filename"] == "a.pdf"
    assert result["data"][0]["status"] is None
    result = await resources_api.list_documents_v1(
        knowledge_base_id=None, limit=50, key=_key(), session=FakeSession(scalars=[[]])
    )
    assert result["count"] == 0

    site = _row(
        name="Shop",
        base_url="https://shop.example",
        status="crawled",
        pages_count=7,
        last_crawled_at=NOW,
    )
    result = await resources_api.list_websites_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[[site]])
    )
    assert result["data"][0]["pages_count"] == 7
    assert result["data"][0]["last_crawled_at"] == NOW.isoformat()


async def test_search_v1_delegates_to_rag(monkeypatch) -> None:
    from app.services import rag_service

    seen: dict = {}

    async def hybrid_search(session, query, org_id, **kwargs):
        seen.update(query=query, org_id=org_id, **kwargs)
        return ["chunk-1", "chunk-2"]

    monkeypatch.setattr(rag_service, "hybrid_search", hybrid_search)
    monkeypatch.setattr(
        rag_service, "dedupe_sources", lambda chunks: [{"title": c} for c in chunks]
    )
    monkeypatch.setattr(rag_service, "compute_confidence", lambda chunks, query: 0.75)
    request = _request({})
    result = await resources_api.search_v1(
        public_helpers.SearchRequest(query="shipping", top_k=4),
        request,
        key=_key(),
        session=FakeSession(),
    )
    assert result == {
        "object": "search.results",
        "query": "shipping",
        "count": 2,
        "confidence": 0.75,
        "results": [{"title": "chunk-1"}, {"title": "chunk-2"}],
    }
    assert seen["project_id"] == PROJECT_ID
    assert seen["top_k"] == 4


async def test_list_workflows_widgets_integrations_v1() -> None:
    workflow = _row(
        name="Onboard",
        description="d",
        status=SimpleNamespace(value="active"),
        run_count=5,
        success_count=4,
        last_run_at=NOW,
    )
    result = await resources_api.list_workflows_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[[workflow]])
    )
    assert result["data"][0]["status"] == "active"
    assert result["data"][0]["run_count"] == 5

    widget = _row(
        name="Chat",
        public_key="pk_1",
        status="published",
        widget_type="chat",
        agent_id=uuid.uuid4(),
        published_at=NOW,
    )
    result = await resources_api.list_widgets_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[[widget]])
    )
    assert result["data"][0]["public_key"] == "pk_1"

    integration = _row(
        provider="shopify",
        category="commerce",
        type=SimpleNamespace(value="oauth"),
        status=None,
        external_account="shop.example",
        last_synced_at=None,
    )
    result = await resources_api.list_integrations_v1(
        limit=50, key=_key(), session=FakeSession(scalars=[[integration]])
    )
    assert result["data"][0]["provider"] == "shopify"
    assert result["data"][0]["status"] is None


async def test_run_workflow_v1_queues_run_and_steps() -> None:
    workflow = _row()
    steps = [
        _row(
            order_index=0,
            type=SimpleNamespace(value="ai_prompt"),
            name="A",
            config={"x": 1},
        ),
        _row(
            order_index=1,
            type=SimpleNamespace(value="notification"),
            name="B",
            config=None,
        ),
    ]
    # WorkflowStep.type is an enum column; use real enum values.
    from app.database.models.workflow import StepType

    steps[0].type = StepType.ai_prompt
    steps[1].type = StepType.notification
    session = FakeSession(get=[workflow], scalars=[steps])
    background = BackgroundTasks()
    result = await resources_api.run_workflow_v1(
        workflow.id,
        public_helpers.WorkflowRunRequest(input={"order": 1}),
        background,
        key=_key(),
        session=session,
    )
    assert result["object"] == "workflow.run"
    assert result["status"] == "queued"
    assert result["run_id"]
    kinds = [type(r).__name__ for r in session.added]
    assert kinds == ["WorkflowRun", "WorkflowRunStep", "WorkflowRunStep"]
    assert session.added[0].steps_total == 2
    assert session.added[0].input == {"order": 1}
    assert session.commits == 1
    assert len(background.tasks) == 1


async def test_run_workflow_v1_missing_deleted_and_stepless() -> None:
    for bad in (None, _row(organization_id=uuid.uuid4()), _row(deleted_at=NOW)):
        with pytest.raises(HTTPException) as exc:
            await resources_api.run_workflow_v1(
                uuid.uuid4(),
                public_helpers.WorkflowRunRequest(),
                BackgroundTasks(),
                key=_key(),
                session=FakeSession(get=[bad]),
            )
        assert exc.value.status_code == 404

    workflow = _row()
    with pytest.raises(HTTPException) as exc:
        await resources_api.run_workflow_v1(
            workflow.id,
            public_helpers.WorkflowRunRequest(),
            BackgroundTasks(),
            key=_key(),
            session=FakeSession(get=[workflow], scalars=[[]]),
        )
    assert exc.value.status_code == 400
    assert "no steps" in exc.value.detail


async def test_usage_and_analytics_v1_org_wide_only(monkeypatch) -> None:
    async def usage_snapshot(_session, org_id):
        return {"organization_id": str(org_id), "metrics": []}

    async def org_overview(_session, org_id, days):
        return {"days": days}

    monkeypatch.setattr(resources_api.usage_service, "usage_snapshot", usage_snapshot)
    monkeypatch.setattr(resources_api.analytics_service, "org_overview", org_overview)

    org_key = _key(project_id=None)
    assert (await resources_api.usage_v1(key=org_key, session=FakeSession()))[
        "organization_id"
    ] == str(ORG_ID)
    assert await resources_api.analytics_v1(
        days=7, key=org_key, session=FakeSession()
    ) == {"days": 7}

    # Project-scoped keys are refused on org-wide aggregates.
    with pytest.raises(HTTPException) as exc:
        await resources_api.usage_v1(key=_key(), session=FakeSession())
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException):
        await resources_api.analytics_v1(days=7, key=_key(), session=FakeSession())


async def test_analytics_module_v1_dispatch_and_unknown(monkeypatch) -> None:
    async def module_fn(_session, _org_id, days):
        return {"module_days": days}

    monkeypatch.setitem(
        resources_api.analytics_service.MODULE_FUNCTIONS, "unit-test", module_fn
    )
    org_key = _key(project_id=None)
    assert await resources_api.analytics_module_v1(
        "unit-test", days=14, key=org_key, session=FakeSession()
    ) == {"module_days": 14}

    with pytest.raises(HTTPException) as exc:
        await resources_api.analytics_module_v1(
            "nope", days=14, key=org_key, session=FakeSession()
        )
    assert exc.value.status_code == 404
    assert "nope" in exc.value.detail

    with pytest.raises(HTTPException) as exc:
        await resources_api.analytics_module_v1(
            "unit-test", days=14, key=_key(), session=FakeSession()
        )
    assert exc.value.status_code == 403


# ── website pages / jobs / logs / analytics ──────────────────────────────────


def _website(**over):
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        status="crawled",
        last_crawled_at=NOW,
        next_crawl_at=None,
        deleted_at=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _page(website_id, **over):
    base = dict(
        id=uuid.uuid4(),
        website_id=website_id,
        knowledge_base_id=uuid.uuid4(),
        url="https://shop.example/about",
        title="About",
        description="d",
        status="crawled",
        status_code=200,
        language="en",
        classification="company",
        word_count=120,
        chunk_count=2,
        depth=1,
        version=1,
        last_crawled_at=NOW,
        created_at=NOW,
        updated_at=NOW,
        markdown="# About",
        content="About us",
    )
    base.update(over)
    return SimpleNamespace(**base)


def _job(website_id, **over):
    base = dict(
        id=uuid.uuid4(),
        website_id=website_id,
        status="completed",
        trigger="manual",
        pages_total=10,
        pages_completed=9,
        pages_failed=1,
        pages_skipped=0,
        chunks_created=20,
        worker_count=1,
        concurrency=0,
        frontier_size=0,
        heartbeat_at=None,
        started_at=NOW,
        finished_at=NOW,
        error=None,
        created_at=NOW,
        updated_at=NOW,
    )
    base.update(over)
    return SimpleNamespace(**base)


async def test_list_pages_with_filters_and_missing_website() -> None:
    website = _website()
    pages = [_page(website.id), _page(website.id, url="https://shop.example/x")]
    session = FakeSession(scalar=[website, 2], scalars=[pages])
    result = await pages_api.list_pages(
        website.id,
        q="about",
        classification="company",
        limit=50,
        offset=0,
        ctx=CTX,
        session=session,
    )
    assert result.total == 2
    assert result.items[0].title == "About"

    session = FakeSession(scalar=[website, None], scalars=[[]])
    result = await pages_api.list_pages(
        website.id,
        q=None,
        classification=None,
        limit=50,
        offset=0,
        ctx=CTX,
        session=session,
    )
    assert result.total == 0 and result.items == []

    with pytest.raises(HTTPException) as exc:
        await pages_api.list_pages(
            uuid.uuid4(),
            q=None,
            classification=None,
            limit=50,
            offset=0,
            ctx=CTX,
            session=FakeSession(scalar=[None]),
        )
    assert exc.value.status_code == 404


async def test_get_page_found_and_missing() -> None:
    website = _website()
    page = _page(website.id)
    detail = await pages_api.get_page(
        website.id, page.id, ctx=CTX, session=FakeSession(scalar=[website, page])
    )
    assert detail.markdown == "# About"

    with pytest.raises(HTTPException) as exc:
        await pages_api.get_page(
            website.id,
            uuid.uuid4(),
            ctx=CTX,
            session=FakeSession(scalar=[website, None]),
        )
    assert exc.value.detail == "Page not found."

    with pytest.raises(HTTPException) as exc:
        await pages_api.get_page(
            uuid.uuid4(), page.id, ctx=CTX, session=FakeSession(scalar=[None])
        )
    assert exc.value.detail == "Website not found."


async def test_list_jobs_and_logs() -> None:
    website = _website()
    job = _job(website.id)
    result = await pages_api.list_jobs(
        website.id,
        limit=20,
        offset=0,
        ctx=CTX,
        session=FakeSession(scalar=[website, 1], scalars=[[job]]),
    )
    assert result.total == 1
    assert result.items[0].pages_completed == 9

    log = SimpleNamespace(
        id=uuid.uuid4(),
        job_id=job.id,
        website_id=website.id,
        url="https://shop.example",
        status="ok",
        level="error",
        message="boom",
        created_at=NOW,
    )
    result = await pages_api.list_job_logs(
        website.id,
        job.id,
        level="error",
        limit=200,
        ctx=CTX,
        session=FakeSession(scalar=[website, 1], scalars=[[log]]),
    )
    assert result.total == 1
    assert result.items[0].message == "boom"

    result = await pages_api.list_job_logs(
        website.id,
        job.id,
        level=None,
        limit=200,
        ctx=CTX,
        session=FakeSession(scalar=[website, 0], scalars=[[]]),
    )
    assert result.total == 0

    for call in (
        lambda s: pages_api.list_jobs(
            uuid.uuid4(), limit=20, offset=0, ctx=CTX, session=s
        ),
        lambda s: pages_api.list_job_logs(
            uuid.uuid4(), job.id, level=None, limit=200, ctx=CTX, session=s
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            await call(FakeSession(scalar=[None]))
        assert exc.value.status_code == 404


async def test_website_analytics_aggregates() -> None:
    website = _website()
    job = _job(website.id)
    session = FakeSession(
        scalar=[website, 8, 1, 2, 30, 900, job],
        execute=[[("company", 5), (None, 6)]],
    )
    result = await pages_api.website_analytics(website.id, ctx=CTX, session=session)
    assert result.website_id == website.id
    assert result.pages_total == 11
    assert result.pages_indexed == 8
    assert result.pages_failed == 1
    assert result.pages_skipped == 2
    assert result.chunks_total == 30
    assert result.word_count_total == 900
    assert result.by_classification == {"company": 5, "other": 6}
    assert result.last_job.id == job.id


async def test_website_analytics_no_job_and_missing_website() -> None:
    website = _website(status="pending", last_crawled_at=None)
    session = FakeSession(
        scalar=[website, None, None, None, None, None, None],
        execute=[[]],
    )
    result = await pages_api.website_analytics(website.id, ctx=CTX, session=session)
    assert result.pages_total == 0
    assert result.by_classification == {}
    assert result.last_job is None

    with pytest.raises(HTTPException) as exc:
        await pages_api.website_analytics(
            uuid.uuid4(), ctx=CTX, session=FakeSession(scalar=[None])
        )
    assert exc.value.status_code == 404
