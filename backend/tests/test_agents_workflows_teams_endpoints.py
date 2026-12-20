"""Endpoint tests for the agents / workflow-versions / teams split modules.

Endpoints are called directly (the pattern used by the chat split tests)
with a queue-backed fake session. Collaborators that would need a live
database or provider (quota, model validation, website crawl) are stubbed
and asserted; the workflow repository and the collaboration team service
run for real against the fake session.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import BackgroundTasks, HTTPException

from app.api.agents import collection, item
from app.api.collaboration import teams as teams_api
from app.api.workflows import versions as versions_api
from app.core.model_catalogue import SAFE_DEFAULT_MODEL
from app.database.models.agent import Agent, AgentStatus, AgentType
from app.database.models.agent_config import AgentConfig
from app.database.models.collaboration import Team, TeamMember
from app.database.models.workflow import StepType, WorkflowTrigger
from app.middleware.org_context import OrgContext
from app.middleware.project_context import ProjectContext
from app.schemas.agents import AgentCreate, AgentUpdate
from app.schemas.collaboration import (
    TeamCreateRequest,
    TeamMemberAddRequest,
    TeamUpdateRequest,
)

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
ORG_ID = uuid.uuid4()
USER_ID = uuid.uuid4()
PROJECT_ID = uuid.uuid4()
CTX = OrgContext(
    user_id=USER_ID,
    auth_subject="user-1",
    organization_id=ORG_ID,
    membership_role="owner",
)
PCTX = ProjectContext(
    user_id=USER_ID,
    organization_id=ORG_ID,
    membership_role="owner",
    project_id=PROJECT_ID,
    project_slug="default",
    is_default_project=True,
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

    def scalars(self):
        return _Scalars(self._rows)

    def all(self):
        return list(self._rows)


class FakeSession:
    """Queue-backed session: each call pops the next queued answer.

    ``scalar`` entries may be callables (evaluated lazily, e.g. to return a
    row the endpoint just added). ``add``/``flush``/``commit`` stamp the
    id/timestamp/config defaults a real flush would populate.
    """

    def __init__(self, *, scalar=(), scalars=(), execute=(), get=()) -> None:
        self.scalar_queue = list(scalar)
        self.scalars_queue = list(scalars)
        self.execute_queue = list(execute)
        self.get_queue = list(get)
        self.added: list = []
        self.deleted: list = []
        self.commits = 0
        self.flushes = 0

    def _stamp(self, row) -> None:
        if getattr(row, "id", None) is None and hasattr(row, "id"):
            row.id = uuid.uuid4()
        for field in ("created_at", "updated_at"):
            if hasattr(row, field) and getattr(row, field) is None:
                setattr(row, field, NOW)
        if isinstance(row, AgentConfig):
            if row.temperature is None:
                row.temperature = 0.70
            if row.language is None:
                row.language = "en-US"
            if row.max_tokens is None:
                row.max_tokens = 1024
            if row.config is None:
                row.config = {}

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
        for row in self.added:
            self._stamp(row)

    async def refresh(self, row) -> None:
        self._stamp(row)

    async def delete(self, row) -> None:
        self.deleted.append(row)

    async def scalar(self, _stmt):
        value = self.scalar_queue.pop(0) if self.scalar_queue else None
        return value() if callable(value) else value

    async def scalars(self, _stmt):
        rows = self.scalars_queue.pop(0) if self.scalars_queue else []
        return _Scalars(rows() if callable(rows) else rows)

    async def execute(self, _stmt):
        rows = self.execute_queue.pop(0) if self.execute_queue else []
        return _ExecuteResult(rows)

    async def get(self, _model, _id):
        return self.get_queue.pop(0) if self.get_queue else None


def _agent(**over) -> Agent:
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        project_id=PROJECT_ID,
        name="Helper",
        description="Answers questions",
        type=AgentType.chat,
        status=AgentStatus.draft,
        model=SAFE_DEFAULT_MODEL,
        avatar_url=None,
        created_by_user_id=USER_ID,
        deleted_at=None,
        created_at=NOW,
        updated_at=NOW,
    )
    base.update(over)
    agent = Agent(**base)
    agent.config = AgentConfig(
        agent_id=agent.id,
        system_prompt="Be helpful.",
        temperature=0.5,
        voice=None,
        language="en-US",
        greeting="Hi",
        max_tokens=512,
        config={},
    )
    return agent


@pytest.fixture
def audit_log(monkeypatch):
    entries: list = []

    def fake_audit(action, **kwargs):
        entries.append((action, kwargs))

    for module in (collection, item, versions_api, teams_api):
        monkeypatch.setattr(module, "audit", fake_audit)
    return entries


@pytest.fixture
def agent_collaborators(monkeypatch):
    calls: dict = {"quota": [], "models": [], "crawls": []}

    async def enforce_quota(_session, org_id, metric):
        calls["quota"].append((org_id, metric))

    async def validate_model(_session, _org_id, model):
        calls["models"].append(model)
        return model

    async def provision(_session, agent, url, _background):
        calls["crawls"].append((agent.id, url))

    monkeypatch.setattr(collection.usage_service, "enforce_quota", enforce_quota)
    for module in (collection, item):
        monkeypatch.setattr(
            module.model_router_service, "validate_agent_model", validate_model
        )
        monkeypatch.setattr(
            module.agent_website_service, "provision_website_crawl", provision
        )
    return calls


# ── agents: collection ───────────────────────────────────────────────────────


async def test_list_agents_with_all_filters(audit_log) -> None:
    rows = [_agent(name="Alpha"), _agent(name="Beta")]
    session = FakeSession(scalar=[2], scalars=[rows])
    result = await collection.list_agents(
        q="alp",
        type_="chat",
        status_="draft",
        model=SAFE_DEFAULT_MODEL,
        limit=10,
        offset=5,
        sort="name",
        pctx=PCTX,
        session=session,
    )
    assert result.total == 2
    assert [a.name for a in result.items] == ["Alpha", "Beta"]
    assert result.limit == 10 and result.offset == 5
    assert result.items[0].system_prompt == "Be helpful."
    assert audit_log[0][0] == "read"
    assert audit_log[0][1]["meta"]["returned"] == 2


async def test_list_agents_defaults_and_invalid_filter(audit_log) -> None:
    session = FakeSession(scalar=[None], scalars=[[]])
    result = await collection.list_agents(
        q=None,
        type_=None,
        status_=None,
        model=None,
        limit=20,
        offset=0,
        sort="-created_at",
        pctx=PCTX,
        session=session,
    )
    assert result.total == 0 and result.items == []

    with pytest.raises(HTTPException) as exc:
        await collection.list_agents(
            q=None,
            type_="carrier-pigeon",
            status_=None,
            model=None,
            limit=20,
            offset=0,
            sort="-created_at",
            pctx=PCTX,
            session=FakeSession(),
        )
    assert exc.value.status_code == 422
    assert "Invalid type" in exc.value.detail


async def test_create_agent_minimal_defaults(audit_log, agent_collaborators) -> None:
    session = FakeSession()
    session.scalar_queue = [lambda: session.added[0]]
    created = await collection.create_agent(
        AgentCreate(name="New", type="support"),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert created.name == "New"
    assert created.type == "support"
    assert created.status == "draft"
    assert created.model == SAFE_DEFAULT_MODEL
    assert created.temperature == 0.70
    assert created.language == "en-US"
    assert created.max_tokens == 1024
    assert created.knowledge_base_ids is None
    assert created.website_url is None
    assert agent_collaborators["quota"] == [(ORG_ID, "agents")]
    assert agent_collaborators["models"] == []
    assert agent_collaborators["crawls"] == []
    assert session.commits == 1
    assert audit_log[-1][0] == "create"


async def test_create_agent_full_with_kb_model_and_website(
    audit_log, agent_collaborators
) -> None:
    kb_id = uuid.uuid4()
    session = FakeSession(scalars=[[kb_id]])
    session.scalar_queue = [
        lambda: session.added[0],
        lambda: session.added[0],
    ]
    created = await collection.create_agent(
        AgentCreate(
            name="Full",
            type="whatsapp",
            description="desc",
            model="vendor/model-x",
            status="paused",
            avatar_url="https://example.com/a.png",
            website_url="  https://example.com  ",
            system_prompt="Prompt",
            temperature=0.2,
            voice="aria",
            language="te-IN",
            greeting="Namaste",
            max_tokens=256,
            knowledge_base_ids=[kb_id, kb_id],  # duplicates collapse
        ),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert created.status == "paused"
    assert created.model == "vendor/model-x"
    assert created.temperature == 0.2
    assert created.language == "te-IN"
    assert created.knowledge_base_ids == [kb_id]
    assert created.website_url == "https://example.com"
    assert agent_collaborators["models"] == ["vendor/model-x"]
    assert agent_collaborators["crawls"][0][1] == "https://example.com"


async def test_create_agent_survives_crawl_provisioning_failure(
    audit_log, monkeypatch
) -> None:
    async def enforce_quota(*_a):
        return None

    async def boom(*_a):
        raise RuntimeError("crawl service down")

    monkeypatch.setattr(collection.usage_service, "enforce_quota", enforce_quota)
    monkeypatch.setattr(
        collection.agent_website_service, "provision_website_crawl", boom
    )
    session = FakeSession()
    session.scalar_queue = [lambda: session.added[0], lambda: session.added[0]]
    created = await collection.create_agent(
        AgentCreate(name="Resilient", type="chat", website_url="https://x.example"),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert created.name == "Resilient"


async def test_create_agent_rejects_foreign_knowledge_base(
    audit_log, agent_collaborators
) -> None:
    kb_id = uuid.uuid4()
    session = FakeSession(scalars=[[]])  # KB not owned by org/project
    with pytest.raises(HTTPException) as exc:
        await collection.create_agent(
            AgentCreate(name="Bad", type="chat", knowledge_base_ids=[kb_id]),
            BackgroundTasks(),
            pctx=PCTX,
            session=session,
        )
    assert exc.value.status_code == 422


async def test_list_agent_models_filters_disabled(monkeypatch) -> None:
    async def router_view(_session, org_id):
        assert org_id == ORG_ID
        return {
            "models": [
                {
                    "id": "m1",
                    "label": "One",
                    "vendor": "v",
                    "tier": "fast",
                    "enabled": True,
                },
                {
                    "id": "m2",
                    "label": "Two",
                    "vendor": "v",
                    "tier": "pro",
                    "enabled": False,
                },
            ],
            "default_model": "m1",
        }

    monkeypatch.setattr(collection.model_router_service, "router_view", router_view)
    result = await collection.list_agent_models(ctx=CTX, session=FakeSession())
    assert result == {
        "models": [
            {"id": "m1", "label": "One", "vendor": "v", "tier": "fast", "enabled": True}
        ],
        "default_model": "m1",
    }


# ── agents: item ─────────────────────────────────────────────────────────────


async def test_get_agent_found_and_missing(audit_log) -> None:
    agent = _agent()
    found = await item.get_agent(agent.id, ctx=CTX, session=FakeSession(scalar=[agent]))
    assert found.id == agent.id and found.is_ready is True

    with pytest.raises(HTTPException) as exc:
        await item.get_agent(uuid.uuid4(), ctx=CTX, session=FakeSession(scalar=[None]))
    assert exc.value.status_code == 404


async def test_update_agent_all_fields(audit_log, agent_collaborators) -> None:
    agent = _agent()
    kb_id = uuid.uuid4()
    session = FakeSession(scalar=[agent, agent], scalars=[[kb_id]])
    updated = await item.update_agent(
        agent.id,
        AgentUpdate(
            name="Renamed",
            description="new desc",
            type="sales",
            model="vendor/model-y",
            avatar_url="https://example.com/b.png",
            status="paused",
            system_prompt="New prompt",
            temperature=0.9,
            voice="nova",
            language="hi-IN",
            greeting="Hello",
            max_tokens=2048,
            website_url=" https://shop.example ",
            assistant_profile="small_business",
            knowledge_base_ids=[kb_id],
        ),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert updated.name == "Renamed"
    assert updated.type == "sales"
    assert updated.status == "paused"
    assert updated.model == "vendor/model-y"
    assert updated.system_prompt == "New prompt"
    assert updated.temperature == 0.9
    assert updated.website_url == "https://shop.example"
    assert updated.knowledge_base_ids == [kb_id]
    assert agent.config.config["assistant_profile"] == "small_business"
    assert session.commits == 1
    assert audit_log[-1][0] == "update"
    assert audit_log[-1][1]["before"]["name"] == "Helper"


async def test_update_agent_legacy_row_gets_config_sidecar(
    audit_log, agent_collaborators
) -> None:
    agent = _agent()
    agent.config = None
    session = FakeSession(scalar=[agent, agent])
    updated = await item.update_agent(
        agent.id,
        AgentUpdate(system_prompt="Fresh prompt", temperature=0.3),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert updated.system_prompt == "Fresh prompt"
    assert updated.temperature == 0.3
    assert agent.config is not None
    assert any(isinstance(row, AgentConfig) for row in session.added)


async def test_update_agent_clear_knowledge_binding(
    audit_log, agent_collaborators
) -> None:
    agent = _agent()
    kb_id = uuid.uuid4()
    agent.config.config = {
        "knowledge_base_ids": [str(kb_id)],
        "website_url": "https://s",
    }
    session = FakeSession(scalar=[agent, agent])
    updated = await item.update_agent(
        agent.id,
        AgentUpdate(knowledge_base_ids=None),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert updated.knowledge_base_ids is None
    assert agent.config.config == {"website_url": "https://s"}


async def test_update_agent_missing_and_project_mismatch(
    audit_log, agent_collaborators
) -> None:
    with pytest.raises(HTTPException) as exc:
        await item.update_agent(
            uuid.uuid4(),
            AgentUpdate(name="x"),
            BackgroundTasks(),
            pctx=PCTX,
            session=FakeSession(scalar=[None]),
        )
    assert exc.value.status_code == 404

    other_project_agent = _agent(project_id=uuid.uuid4())
    with pytest.raises(HTTPException) as exc:
        await item.update_agent(
            other_project_agent.id,
            AgentUpdate(knowledge_base_ids=[uuid.uuid4()]),
            BackgroundTasks(),
            pctx=PCTX,
            session=FakeSession(scalar=[other_project_agent]),
        )
    assert exc.value.status_code == 422


async def test_update_agent_activation_requires_readiness(
    audit_log, agent_collaborators
) -> None:
    agent = _agent()
    agent.config.system_prompt = "   "
    with pytest.raises(HTTPException) as exc:
        await item.update_agent(
            agent.id,
            AgentUpdate(status="active"),
            BackgroundTasks(),
            pctx=PCTX,
            session=FakeSession(scalar=[agent]),
        )
    assert exc.value.status_code == 422
    assert "system prompt" in exc.value.detail
    assert agent.status is AgentStatus.draft


async def test_update_agent_activation_crawls_website(
    audit_log, agent_collaborators
) -> None:
    agent = _agent()
    agent.config.config = {"website_url": "https://shop.example"}
    session = FakeSession(scalar=[agent, agent, agent])
    updated = await item.update_agent(
        agent.id,
        AgentUpdate(status="active"),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert updated.status == "active"
    assert agent_collaborators["crawls"] == [(agent.id, "https://shop.example")]


async def test_update_agent_activation_survives_crawl_failure(
    audit_log, monkeypatch
) -> None:
    async def boom(*_a):
        raise RuntimeError("crawl down")

    monkeypatch.setattr(item.agent_website_service, "provision_website_crawl", boom)
    agent = _agent()
    agent.config.config = {"website_url": "https://shop.example"}
    session = FakeSession(scalar=[agent, agent, agent])
    updated = await item.update_agent(
        agent.id,
        AgentUpdate(status="active"),
        BackgroundTasks(),
        pctx=PCTX,
        session=session,
    )
    assert updated.status == "active"


async def test_delete_agent_soft_deletes_and_missing_404(audit_log) -> None:
    agent = _agent()
    session = FakeSession(scalar=[agent])
    response = await item.delete_agent(agent.id, ctx=CTX, session=session)
    assert response.status_code == 204
    assert agent.deleted_at is not None
    assert session.commits == 1
    assert audit_log[-1][0] == "delete"

    with pytest.raises(HTTPException) as exc:
        await item.delete_agent(
            uuid.uuid4(), ctx=CTX, session=FakeSession(scalar=[None])
        )
    assert exc.value.status_code == 404


# ── workflow versions (real repository over the fake session) ────────────────


def _workflow(**over):
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        name="Onboarding",
        description="old",
        status="draft",
        trigger_type=WorkflowTrigger.manual,
        trigger_config={},
        created_by=USER_ID,
        run_count=3,
        success_count=2,
        last_run_at=None,
        created_at=NOW,
        updated_at=NOW,
        deleted_at=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _step(workflow_id, **over):
    base = dict(
        id=uuid.uuid4(),
        workflow_id=workflow_id,
        organization_id=ORG_ID,
        order_index=0,
        type=StepType.ai_prompt,
        name="Draft reply",
        config={},
        created_at=NOW,
        updated_at=NOW,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _version(workflow_id, version=1, snapshot=None):
    return SimpleNamespace(
        id=uuid.uuid4(),
        workflow_id=workflow_id,
        organization_id=ORG_ID,
        version=version,
        snapshot=snapshot or {},
        created_by=USER_ID,
        created_at=NOW,
    )


async def test_list_versions_and_missing_workflow(audit_log) -> None:
    workflow = _workflow()
    rows = [_version(workflow.id, 2), _version(workflow.id, 1)]
    session = FakeSession(get=[workflow], scalars=[rows])
    result = await versions_api.list_versions(workflow.id, ctx=CTX, session=session)
    assert result.total == 2
    assert [v.version for v in result.items] == [2, 1]

    with pytest.raises(HTTPException) as exc:
        await versions_api.list_versions(
            uuid.uuid4(), ctx=CTX, session=FakeSession(get=[None])
        )
    assert exc.value.status_code == 404

    # A workflow from another org is invisible through the repository.
    foreign = _workflow(organization_id=uuid.uuid4())
    with pytest.raises(HTTPException):
        await versions_api.list_versions(
            foreign.id, ctx=CTX, session=FakeSession(get=[foreign])
        )


async def test_rollback_version_applies_snapshot(audit_log) -> None:
    workflow = _workflow()
    current = [_step(workflow.id)]
    snapshot = {
        "name": "Restored name",
        "description": "restored",
        "trigger_type": "schedule",
        "trigger_config": {"cron": "0 9 * * *"},
        "steps": [
            {
                "type": "ai_prompt",
                "name": "Write",
                "config": {"p": 1},
                "order_index": 0,
            },
            {"type": "not-a-step", "name": "Skip me"},
            {"type": "notification", "name": "", "config": None},
        ],
    }
    target = _version(workflow.id, 1, snapshot)
    restored_steps = [_step(workflow.id, name="Write")]
    session = FakeSession(
        get=[workflow],
        scalars=[[target], current, restored_steps],
        scalar=[2],  # max existing version -> next is 3
    )
    detail = await versions_api.rollback_version(
        workflow.id, 1, ctx=CTX, session=session
    )
    assert detail.name == "Restored name"
    assert workflow.description == "restored"
    assert workflow.trigger_type is WorkflowTrigger.schedule
    assert workflow.trigger_config == {"cron": "0 9 * * *"}
    assert session.deleted == current
    assert session.commits == 1
    # Current state was snapshotted as version 3 before applying the target,
    # and only the valid snapshot steps were recreated.
    added_types = [type(row).__name__ for row in session.added]
    assert added_types == ["WorkflowVersion", "WorkflowStep", "WorkflowStep"]
    assert session.added[0].version == 3
    assert session.added[0].snapshot["name"] == "Onboarding"
    assert session.added[2].name == "Step"  # blank name defaults
    assert audit_log[-1][0] == "rollback"
    assert audit_log[-1][1]["meta"] == {"to_version": 1}


async def test_rollback_empty_snapshot_keeps_name_and_trigger(audit_log) -> None:
    workflow = _workflow()
    target = _version(workflow.id, 1, None)
    session = FakeSession(get=[workflow], scalars=[[target], [], []], scalar=[None])
    detail = await versions_api.rollback_version(
        workflow.id, 1, ctx=CTX, session=session
    )
    assert detail.name == "Onboarding"
    assert workflow.description is None
    assert workflow.trigger_type is WorkflowTrigger.manual
    assert workflow.trigger_config == {}
    assert session.added[0].version == 1  # no prior versions -> next is 1


async def test_rollback_missing_workflow_or_version(audit_log) -> None:
    with pytest.raises(HTTPException) as exc:
        await versions_api.rollback_version(
            uuid.uuid4(), 1, ctx=CTX, session=FakeSession(get=[None])
        )
    assert exc.value.detail == "Workflow not found."

    workflow = _workflow()
    with pytest.raises(HTTPException) as exc:
        await versions_api.rollback_version(
            workflow.id, 9, ctx=CTX, session=FakeSession(get=[workflow], scalars=[[]])
        )
    assert exc.value.detail == "Version not found."


# ── teams (real collaboration service over the fake session) ─────────────────


def _team(**over) -> Team:
    base = dict(
        id=uuid.uuid4(),
        organization_id=ORG_ID,
        name="Support",
        description="front line",
        color="indigo",
        icon="headset",
        created_by_user_id=USER_ID,
        deleted_at=None,
        created_at=NOW,
        updated_at=NOW,
    )
    base.update(over)
    return Team(**base)


def _member(team_id, user_id=USER_ID, role="lead") -> TeamMember:
    return TeamMember(
        id=uuid.uuid4(),
        team_id=team_id,
        user_id=user_id,
        role=role,
        joined_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


async def test_list_teams_with_member_counts(audit_log) -> None:
    team = _team()
    session = FakeSession(execute=[[team], [(team.id, 4)]])
    result = await teams_api.list_teams(ctx=CTX, session=session)
    assert result["teams"][0]["name"] == "Support"
    assert result["teams"][0]["member_count"] == 4

    empty = await teams_api.list_teams(ctx=CTX, session=FakeSession(execute=[[], []]))
    assert empty == {"teams": []}


async def test_create_team_logs_activity_and_returns_detail(audit_log) -> None:
    session = FakeSession()
    # After creation the endpoint re-reads the team: scalar -> the added
    # Team, then members, then the user directory rows.
    session.scalar_queue = [lambda: session.added[0]]

    # Members query returns the creator membership created by the service;
    # directory query returns one user row.
    def member_rows():
        return [row for row in session.added if isinstance(row, TeamMember)]

    calls = {"n": 0}

    async def execute(stmt):
        calls["n"] += 1
        if calls["n"] == 1:
            return _ExecuteResult(member_rows())
        return _ExecuteResult([(USER_ID, "Owner Name", "owner@example.com", None)])

    session.execute = execute  # type: ignore[method-assign]
    result = await teams_api.create_team(
        TeamCreateRequest(
            name="Sales", description="closers", color="teal", icon="phone"
        ),
        ctx=CTX,
        session=session,
    )
    assert result["name"] == "Sales"
    assert result["members"][0]["role"] == "lead"
    assert result["members"][0]["user"]["name"] == "Owner Name"
    added_types = [type(row).__name__ for row in session.added]
    assert added_types == ["Team", "TeamMember", "ActivityEvent"]
    assert audit_log[-1][0] == "create"


async def test_create_team_vanished_before_reread_404(audit_log) -> None:
    session = FakeSession(scalar=[None])
    with pytest.raises(HTTPException) as exc:
        await teams_api.create_team(
            TeamCreateRequest(name="Ghost"), ctx=CTX, session=session
        )
    assert exc.value.status_code == 404


async def test_get_team_found_and_missing(audit_log) -> None:
    team = _team()
    member = _member(team.id)
    session = FakeSession(
        scalar=[team],
        execute=[[member], [(USER_ID, None, "owner@example.com", None)]],
    )
    result = await teams_api.get_team(team.id, ctx=CTX, session=session)
    assert result["id"] == str(team.id)
    assert result["members"][0]["user"]["name"] == "owner"

    with pytest.raises(HTTPException) as exc:
        await teams_api.get_team(
            uuid.uuid4(), ctx=CTX, session=FakeSession(scalar=[None])
        )
    assert exc.value.status_code == 404


async def test_update_team_and_missing_paths(audit_log) -> None:
    team = _team()
    session = FakeSession(
        scalar=[team, team],
        execute=[[], []],
    )
    result = await teams_api.update_team(
        team.id,
        TeamUpdateRequest(name="Renamed", color="amber"),
        ctx=CTX,
        session=session,
    )
    assert result["name"] == "Renamed"
    assert team.color == "amber"
    assert team.description == "front line"  # untouched field preserved

    with pytest.raises(HTTPException):
        await teams_api.update_team(
            uuid.uuid4(),
            TeamUpdateRequest(name="x"),
            ctx=CTX,
            session=FakeSession(scalar=[None]),
        )

    # Updated but gone on re-read.
    with pytest.raises(HTTPException):
        await teams_api.update_team(
            team.id,
            TeamUpdateRequest(name="y"),
            ctx=CTX,
            session=FakeSession(scalar=[team, None]),
        )


async def test_delete_team_and_missing(audit_log) -> None:
    team = _team()
    session = FakeSession(scalar=[team])
    result = await teams_api.delete_team(team.id, ctx=CTX, session=session)
    assert result == {"status": "deleted", "id": str(team.id)}
    assert team.deleted_at is not None
    assert audit_log[-1][0] == "delete"

    with pytest.raises(HTTPException):
        await teams_api.delete_team(
            uuid.uuid4(), ctx=CTX, session=FakeSession(scalar=[None])
        )


async def test_add_team_member_new_existing_and_missing(audit_log) -> None:
    team = _team()
    new_user = uuid.uuid4()
    session = FakeSession(
        scalar=[team, None, team],
        execute=[[], []],
    )
    result = await teams_api.add_team_member(
        team.id,
        TeamMemberAddRequest(user_id=new_user, role="editor"),
        ctx=CTX,
        session=session,
    )
    assert result["id"] == str(team.id)
    added_members = [r for r in session.added if isinstance(r, TeamMember)]
    assert added_members[0].user_id == new_user
    assert added_members[0].role == "editor"

    # Existing member: role is updated in place.
    existing = _member(team.id, user_id=new_user, role="viewer")
    session = FakeSession(scalar=[team, existing, team], execute=[[], []])
    await teams_api.add_team_member(
        team.id,
        TeamMemberAddRequest(user_id=new_user, role="contributor"),
        ctx=CTX,
        session=session,
    )
    assert existing.role == "contributor"

    with pytest.raises(HTTPException):
        await teams_api.add_team_member(
            uuid.uuid4(),
            TeamMemberAddRequest(user_id=new_user),
            ctx=CTX,
            session=FakeSession(scalar=[None]),
        )

    # Member added but team gone on re-read.
    with pytest.raises(HTTPException):
        await teams_api.add_team_member(
            team.id,
            TeamMemberAddRequest(user_id=uuid.uuid4()),
            ctx=CTX,
            session=FakeSession(scalar=[team, None, None]),
        )


async def test_remove_team_member_and_missing(audit_log) -> None:
    team = _team()
    member = _member(team.id)
    session = FakeSession(scalar=[member])
    result = await teams_api.remove_team_member(
        team.id, member.id, ctx=CTX, session=session
    )
    assert result == {"status": "removed", "id": str(member.id)}
    assert session.deleted == [member]

    with pytest.raises(HTTPException) as exc:
        await teams_api.remove_team_member(
            team.id, uuid.uuid4(), ctx=CTX, session=FakeSession(scalar=[None])
        )
    assert exc.value.detail == "Member not found."
