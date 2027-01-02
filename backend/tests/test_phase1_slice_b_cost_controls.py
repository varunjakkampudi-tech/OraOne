"""Phase 1 Slice B: channel ownership, AI cost controls, storage quota.

All fixtures are clearly fake; no provider is contacted (provider objects
are stubs and delivery functions are monkeypatched).
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.model_catalogue import (
    SAFE_DEFAULT_MODEL,
    get_model,
    is_allowed_model,
)
from app.database.models.agent import Agent
from app.database.models.agent_channel import AgentChannel, verification_status
from app.providers import DEFAULT_MODEL
from app.services import (
    assistants,
    channels_service,
    model_router_service,
    quotas,
    usage_service,
    widget_service,
    workflow_engine,
)
from app.services.usage_service import (
    reservations as usage_reservations,
    ai_reservations as usage_ai_reservations,
)
from app.services.workflow import ai_steps as workflow_ai_steps

ORG = uuid.UUID("cccccccc-0000-0000-0000-000000000003")


# ───────────────────────── cheap default + allowlist ─────────────────────────


def test_cheap_default_everywhere():
    assert SAFE_DEFAULT_MODEL == "google/gemini-2.5-flash"
    assert DEFAULT_MODEL == SAFE_DEFAULT_MODEL
    assert Agent.__table__.c.model.default.arg == SAFE_DEFAULT_MODEL
    # The premium model remains in the catalogue for entitled plans only.
    assert get_model("openai/gpt-5.5") is not None


def test_free_plan_allowlist_is_cheapest_tier_only():
    assert is_allowed_model("google/gemini-2.5-flash", "free")
    assert not is_allowed_model("google/gemini-2.5-pro", "free")
    assert not is_allowed_model("openai/gpt-5.5", "free")
    assert is_allowed_model("openai/gpt-5.5", "business")
    # Arbitrary provider ids are never allowed, on any plan.
    assert not is_allowed_model("someone/expensive-model", "enterprise")
    assert not is_allowed_model("", "enterprise")


@pytest.mark.asyncio
async def test_validate_agent_model_rejects_arbitrary_and_above_plan(monkeypatch):
    async def _plan_code(_session, _org):
        return "free"

    async def _no_policy(_session, _org):
        return None

    monkeypatch.setattr(model_router_service, "_plan_code", _plan_code)
    monkeypatch.setattr(model_router_service, "get_policy", _no_policy)

    assert (
        await model_router_service.validate_agent_model(
            None, ORG, "google/gemini-2.5-flash"
        )
        == "google/gemini-2.5-flash"
    )
    with pytest.raises(HTTPException) as exc:
        await model_router_service.validate_agent_model(None, ORG, "openai/gpt-5.5")
    assert exc.value.status_code == 402
    with pytest.raises(HTTPException) as exc:
        await model_router_service.validate_agent_model(None, ORG, "evil/model-x")
    assert exc.value.status_code == 422


# ───────────────────────── channel ownership ─────────────────────────


def test_unique_constraint_on_routing_identifier():
    names = {c.name for c in AgentChannel.__table__.constraints}
    assert "uq_agent_channels_routing_identifier" in names


def test_migration_0074_chains_and_fails_closed_on_duplicates():
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261019_0074_channel_ownership.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0074", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0074"
    assert module.down_revision == "0073"
    source = path.read_text()
    assert "duplicate" in source.lower()
    assert "identifier_verified" in source


def _channel_row(channel="email", identifier="support@example.test"):
    return AgentChannel(
        id=uuid.uuid4(),
        organization_id=ORG,
        agent_id=uuid.uuid4(),
        channel=channel,
        enabled=True,
        status="active",
        configuration={"inbound_address": identifier}
        if channel == "email"
        else {"phone_number_id": identifier},
        routing_identifier=identifier,
        identifier_verified=False,
    )


def test_verification_status_states():
    row = _channel_row()
    assert verification_status(row) == "pending_verification"
    row.identifier_verified = True
    assert verification_status(row) == "verified"
    row.channel = "chat"
    row.routing_identifier = None
    assert verification_status(row) == "not_required"


@pytest.mark.asyncio
async def test_email_code_proof_verifies_and_never_stores_plaintext(monkeypatch):
    row = _channel_row()
    agent = SimpleNamespace(id=row.agent_id, organization_id=ORG)
    delivered: dict[str, str] = {}

    async def _ensure(_session, _agent):
        return [row]

    async def _deliver(address, code):
        delivered[address] = code
        return True

    class _Session:
        async def flush(self):
            return None

    monkeypatch.setattr(channels_service, "ensure_channels", _ensure)
    monkeypatch.setattr(channels_service, "_deliver_code_email", _deliver)

    challenge = await channels_service.issue_verification_challenge(
        _Session(), agent, "email"
    )
    assert challenge.delivered is True
    assert challenge.verification_status == "pending_verification"
    code = delivered["support@example.test"]
    # Only the hash is stored; the plaintext code appears nowhere on the row.
    assert row.verification_challenge_hash != code
    assert code not in str(row.configuration)

    with pytest.raises(HTTPException) as exc:
        await channels_service.verify_channel_ownership(
            _Session(),
            agent,
            "email",
            code="00000000" if code != "00000000" else "11111111",
        )
    assert exc.value.status_code == 422
    assert row.identifier_verified is False

    verified = await channels_service.verify_channel_ownership(
        _Session(), agent, "email", code=code
    )
    assert verified.identifier_verified is True
    assert verified.verification_challenge_hash is None


@pytest.mark.asyncio
async def test_whatsapp_verification_requires_meta_graph_proof(monkeypatch):
    row = _channel_row(channel="whatsapp", identifier="100200300400500")
    agent = SimpleNamespace(id=row.agent_id, organization_id=ORG)

    async def _ensure(_session, _agent):
        return [row]

    class _Session:
        async def flush(self):
            return None

    monkeypatch.setattr(channels_service, "ensure_channels", _ensure)

    async def _graph_no(_row, _identifier):
        return False

    monkeypatch.setattr(channels_service, "_verify_via_meta_graph", _graph_no)
    with pytest.raises(HTTPException) as exc:
        await channels_service.verify_channel_ownership(_Session(), agent, "whatsapp")
    assert exc.value.status_code == 422
    assert row.identifier_verified is False

    async def _graph_yes(_row, _identifier):
        return True

    monkeypatch.setattr(channels_service, "_verify_via_meta_graph", _graph_yes)
    verified = await channels_service.verify_channel_ownership(
        _Session(), agent, "whatsapp"
    )
    assert verified.identifier_verified is True


# ───────────────────────── metering on bypassed paths ─────────────────────────


def _recording_meters(monkeypatch, *, refuse: str | None = None):
    reserved: list[tuple[str, int]] = []
    settled: list[tuple[str, int, int]] = []

    async def _reserve(_session, _org, metric, amount, **_kwargs):
        reserved.append((metric, amount))
        return metric != refuse

    async def _settle(_session, _org, metric, reserved_amount, actual, **_kwargs):
        settled.append((metric, reserved_amount, actual))

    monkeypatch.setattr(usage_reservations, "reserve_metered", _reserve)
    monkeypatch.setattr(usage_ai_reservations, "reserve_metered", _reserve)
    monkeypatch.setattr(usage_reservations, "settle_metered", _settle)
    monkeypatch.setattr(usage_ai_reservations, "settle_metered", _settle)
    return reserved, settled


@pytest.mark.asyncio
async def test_assistants_playground_is_metered(monkeypatch):
    reserved, _settled = _recording_meters(monkeypatch)

    class _Provider:
        async def chat(self, messages, **kwargs):
            assert kwargs["model"] == SAFE_DEFAULT_MODEL
            return SimpleNamespace(
                content='{"answer": "ok", "steps": [], "related": []}',
                usage=SimpleNamespace(
                    prompt_tokens=10, completion_tokens=5, total_tokens=15
                ),
            )

    monkeypatch.setattr(assistants, "get_provider", lambda: _Provider())
    out = await assistants.run(
        "copilot",
        {"question": "how do I add a widget?"},
        session=object(),
        organization_id=ORG,
    )
    assert out["generated"] is True
    metrics = [m for m, _ in reserved]
    assert "ai_messages" in metrics
    assert "ai_cost_micro_usd" in metrics
    assert "ai_cost_micro_usd_daily" in metrics


@pytest.mark.asyncio
async def test_assistants_without_org_never_calls_model(monkeypatch):
    def _boom():
        raise AssertionError("model must not be called without metering")

    monkeypatch.setattr(assistants, "get_provider", _boom)
    out = await assistants.run("copilot", {"question": "hi"})
    assert out["generated"] is False


@pytest.mark.asyncio
async def test_workflow_ai_step_is_metered_and_allowlisted(monkeypatch):
    reserved, _settled = _recording_meters(monkeypatch)
    seen_models: list[str] = []

    async def _resolve(_session, _org, requested):
        # Router behaviour: arbitrary/above-plan requests resolve cheap.
        return SAFE_DEFAULT_MODEL

    class _Provider:
        async def chat(self, messages, **kwargs):
            seen_models.append(kwargs["model"])
            return SimpleNamespace(
                content="done",
                usage=SimpleNamespace(
                    prompt_tokens=8, completion_tokens=2, total_tokens=10
                ),
            )

    monkeypatch.setattr(workflow_engine.model_router_service, "resolve", _resolve)
    monkeypatch.setattr(workflow_ai_steps, "get_provider", lambda: _Provider())
    workflow = SimpleNamespace(organization_id=ORG)

    class _Session:
        # Settlement records the auxiliary-cost row on the session.
        def __init__(self):
            self.added: list = []

        def add(self, row):
            self.added.append(row)

        async def flush(self):
            return None

        def begin_nested(self):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def _nested():
                yield

            return _nested()

    session = _Session()
    text = await workflow_engine._chat(
        session,
        workflow,
        {"model": "evil/expensive-model"},
        "system",
        "hello",
    )
    assert text == "done"
    assert seen_models == [SAFE_DEFAULT_MODEL]
    assert "ai_messages" in [m for m, _ in reserved]
    # No reply row carries this cost, so settlement records it as an
    # auxiliary call under the workflow purpose.
    assert [row.purpose for row in session.added] == ["workflow"]


@pytest.mark.asyncio
async def test_usd_cap_refusal_refunds_everything(monkeypatch):
    reserved, settled = _recording_meters(monkeypatch, refuse="ai_cost_micro_usd")
    reservation = await usage_service.reserve_ai_call(
        object(),
        ORG,
        model=SAFE_DEFAULT_MODEL,
        prompt_tokens=100,
        max_output_tokens=100,
    )
    assert reservation is None
    # Message + tokens + daily dollars were reserved, then all refunded.
    assert settled
    assert all(actual == 0 for _metric, _reserved, actual in settled)


def test_ai_messages_default_cap_fails_closed():
    spec = usage_service.METERED_METRICS["ai_messages"]
    assert usage_service._metered_limit({}, spec) == 100
    assert usage_service._metered_limit({"ai_messages_per_day": -1}, spec) == -1
    cost_spec = usage_service.METERED_METRICS["ai_cost_micro_usd"]
    assert usage_service._metered_limit({}, cost_spec) > 0


# ───────────────────────── per-widget daily cap ─────────────────────────


def test_widget_daily_cap_configuration(monkeypatch):
    monkeypatch.delenv("WIDGET_DAILY_AI_MESSAGE_CAP", raising=False)
    widget = SimpleNamespace(id=uuid.uuid4(), organization_id=ORG, settings={})
    assert widget_service.widget_daily_ai_cap(widget) == 100
    widget.settings = {"daily_ai_message_cap": 7}
    assert widget_service.widget_daily_ai_cap(widget) == 7
    widget.settings = {"daily_ai_message_cap": "junk"}
    assert widget_service.widget_daily_ai_cap(widget) == 100


@pytest.mark.asyncio
async def test_widget_cap_reservation_uses_widget_counter(monkeypatch):
    calls: list[dict] = []

    async def _reserve_counter(session, org, metric, amount, *, limit, granularity):
        calls.append({"metric": metric, "limit": limit, "amount": amount})
        return limit > 0

    monkeypatch.setattr(usage_service, "reserve_counter", _reserve_counter)
    widget = SimpleNamespace(
        id=uuid.uuid4(), organization_id=ORG, settings={"daily_ai_message_cap": 3}
    )
    assert await widget_service.reserve_widget_daily_message(object(), widget)
    assert calls[0]["metric"] == f"widget_ai:{widget.id}"
    assert calls[0]["limit"] == 3


# ───────────────────────── storage quota + types ─────────────────────────


@pytest.mark.parametrize(
    "filename,content_type,body",
    [
        ("notes.txt", "text/plain", b"hello"),
        ("guide.pdf", "application/pdf", b"%PDF-1.7 fake"),
        ("data.csv", "text/csv", b"a,b\n1,2"),
        ("deck.pptx", None, b"PK\x03\x04fake"),
    ],
)
def test_document_types_allowed(filename, content_type, body):
    quotas.validate_document_type(filename, content_type, body)


@pytest.mark.parametrize(
    "filename,content_type,body",
    [
        ("evil.exe", "application/octet-stream", b"MZfake"),
        ("script.sh", "text/plain", b"#!/bin/sh"),
        ("fake.pdf", "application/pdf", b"not a pdf"),
        ("fake.docx", None, b"not a zip"),
        ("notes.txt", "application/pdf", b"hello"),
        ("binary.txt", "text/plain", b"a\x00b"),
        ("noextension", "text/plain", b"hello"),
    ],
)
def test_document_types_rejected(filename, content_type, body):
    with pytest.raises(HTTPException) as exc:
        quotas.validate_document_type(filename, content_type, body)
    assert exc.value.status_code == 415


@pytest.mark.asyncio
async def test_storage_quota_rejection(monkeypatch):
    async def _subscription(_session, _org):
        return SimpleNamespace(
            plan=SimpleNamespace(code="free", limits={"storage_mb": 1})
        )

    async def _used(_session, _org):
        return 900_000

    monkeypatch.setattr(
        "app.services.billing_service.get_or_create_subscription", _subscription
    )
    monkeypatch.setattr(quotas, "document_storage_used_bytes", _used)

    # 900KB used of 1MB: a 200KB upload is refused before storage.
    with pytest.raises(HTTPException) as exc:
        await quotas.enforce_document_storage_quota(object(), ORG, 200_000)
    assert exc.value.status_code == 413
    # A small upload that fits is allowed.
    await quotas.enforce_document_storage_quota(object(), ORG, 100_000)
