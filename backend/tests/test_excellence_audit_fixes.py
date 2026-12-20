"""Regression tests for the 2026-12-18 excellence-audit fixes.

Covers: fail-closed authorization enforcement defaults, explicit-null
semantics for lead unassign and assistant knowledge-binding clear, and
the widget transcript polling endpoint registration.
"""

import uuid

from app.schemas.agents import AgentUpdate
from app.schemas.leads import LeadUpdate
from app.services import authorization as azm


def test_enforce_flag_explicit_env_wins(monkeypatch):
    monkeypatch.setenv("AUTHZ_ENFORCE_QUOTAS", "false")
    assert azm._enforce_flag("AUTHZ_ENFORCE_QUOTAS") is False
    monkeypatch.setenv("AUTHZ_ENFORCE_QUOTAS", "true")
    assert azm._enforce_flag("AUTHZ_ENFORCE_QUOTAS") is True


def test_enforce_flag_unset_or_empty_follows_environment(monkeypatch):
    from app.core.config import settings

    monkeypatch.delenv("AUTHZ_ENFORCE_QUOTAS", raising=False)
    assert azm._enforce_flag("AUTHZ_ENFORCE_QUOTAS") is settings.is_production
    # A copied .env.example leaves the value empty: that must not silently
    # disable enforcement in production.
    monkeypatch.setenv("AUTHZ_ENFORCE_QUOTAS", "")
    assert azm._enforce_flag("AUTHZ_ENFORCE_QUOTAS") is settings.is_production


def test_lead_update_explicit_null_unassign_is_distinguishable():
    omitted = LeadUpdate(notes="hi")
    cleared = LeadUpdate(assigned_to=None)
    assigned = LeadUpdate(assigned_to=uuid.uuid4())
    assert "assigned_to" not in omitted.model_fields_set
    assert "assigned_to" in cleared.model_fields_set
    assert cleared.assigned_to is None
    assert assigned.assigned_to is not None


def test_agent_update_explicit_null_clears_knowledge_binding():
    omitted = AgentUpdate(name="A")
    cleared = AgentUpdate(knowledge_base_ids=None)
    explicit = AgentUpdate(knowledge_base_ids=[])
    assert "knowledge_base_ids" not in omitted.model_fields_set
    assert "knowledge_base_ids" in cleared.model_fields_set
    assert cleared.knowledge_base_ids is None
    assert explicit.knowledge_base_ids == []


def test_widget_messages_polling_route_is_registered():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.widgets.public import public_router

    app = FastAPI()
    app.include_router(public_router)
    spec = TestClient(app).get("/openapi.json").json()["paths"]
    assert "get" in spec["/api/widget/messages"]
    assert "post" in spec["/api/widget/lead"]
    assert "post" in spec["/api/widget/escalate"]
