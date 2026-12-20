"""Unit tests for the workspace-intelligence package.

The service functions degrade to safe results on empty data and compute
transparent heuristics from org-scoped rows. These tests drive them with a
queued fake session (no database) covering the empty, populated and
provider-offline paths.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services import workspace_intelligence as wi
from app.services.workspace_intelligence import common, simulation

ORG = uuid.uuid4()


class FakeResult:
    def __init__(self, rows=None, scalars=None):
        self._rows = rows or []
        self._scalars = scalars or []

    def all(self):
        return self._rows or self._scalars

    def scalars(self):
        return self

    def first(self):
        return self._scalars[0] if self._scalars else None


class FakeSession:
    """Queued scalar/execute answers; unqueued calls return empty."""

    def __init__(self, scalars=None, results=None):
        self._scalars = list(scalars or [])
        self._results = list(results or [])

    async def scalar(self, stmt):
        return self._scalars.pop(0) if self._scalars else 0

    async def execute(self, stmt):
        return self._results.pop(0) if self._results else FakeResult()


class BrokenSession:
    async def scalar(self, stmt):
        raise RuntimeError("db down")

    async def execute(self, stmt):
        raise RuntimeError("db down")


# --------------------------------------------------------------------------- #
# common helpers
# --------------------------------------------------------------------------- #
def test_common_helpers():
    assert common._clamp(150) == 100
    assert common._clamp(-5) == 0
    assert common._clamp(42) == 42
    assert common._round(1.2345) == 1.23
    assert common._round("not-a-number") == 0.0
    assert common._iso(None) is None
    assert common._iso(datetime(2026, 1, 2, tzinfo=timezone.utc)).startswith(
        "2026-01-02"
    )
    assert common._now().tzinfo is not None


async def test_count_and_scalar_degrade_on_error():
    assert await common._count(BrokenSession(), None) == 0
    assert await common._scalar(BrokenSession(), None, default=7.5) == 7.5
    assert await common._count(FakeSession(scalars=[3]), None) == 3
    assert await common._scalar(FakeSession(scalars=[2.5]), None) == 2.5


# --------------------------------------------------------------------------- #
# optimization score / knowledge coverage
# --------------------------------------------------------------------------- #
async def test_optimization_score_empty_workspace():
    out = await wi.optimization_score(FakeSession(), ORG)
    assert out["grade"] in {"C", "D"}
    assert len(out["categories"]) == 10
    titles = {r["title"] for r in out["recommendations"]}
    assert "Add an automation workflow" in titles
    assert "Connect a CRM/calendar" in titles
    assert out["stats"]["agents"] == 0


async def test_optimization_score_healthy_workspace():
    # agents, kbs, docs, processed, integrations, workflows, convs, leads,
    # won, avg_dur, agents_with_prompt
    scalars = [3, 2, 10, 10, 4, 5, 100, 40, 30, 120.0, 3]
    out = await wi.optimization_score(FakeSession(scalars=scalars), ORG)
    assert out["overall"] >= 70
    assert out["grade"] in {"A", "B"}
    assert out["recommendations"][0]["title"] == "Workspace is healthy"


async def test_optimization_score_flags_low_conversion_and_long_chats():
    scalars = [1, 1, 4, 1, 1, 1, 50, 10, 1, 400.0, 1]
    out = await wi.optimization_score(FakeSession(scalars=scalars), ORG)
    titles = {r["title"] for r in out["recommendations"]}
    assert "Strengthen your knowledge base" in titles
    assert "Improve lead qualification" in titles
    assert "Trim conversation length" in titles


async def test_knowledge_coverage_empty():
    out = await wi.knowledge_coverage(FakeSession(), ORG)
    assert out["coverage"] == 0.0
    assert out["findings"][0]["type"] == "empty"


async def test_knowledge_coverage_findings():
    # total, processed, failed, stale, websites, agent_msgs, grounded
    scalars = [10, 5, 2, 3, 1, 20, 5]
    session = FakeSession(
        scalars=scalars, results=[FakeResult(rows=[("abc", 3), ("def", 2)])]
    )
    out = await wi.knowledge_coverage(session, ORG)
    assert out["coverage"] == 50.0
    assert out["totals"]["duplicates"] == 3
    assert out["totals"]["pending"] == 3
    types = {f["type"] for f in out["findings"]}
    assert {"failed", "duplicate", "stale", "ungrounded", "pending"} <= types


async def test_knowledge_coverage_healthy():
    scalars = [10, 10, 0, 0, 2, 20, 18]
    out = await wi.knowledge_coverage(FakeSession(scalars=scalars), ORG)
    assert out["coverage"] == 100.0
    assert out["findings"][0]["type"] == "ok"


# --------------------------------------------------------------------------- #
# revenue attribution
# --------------------------------------------------------------------------- #
async def test_revenue_attribution_empty():
    out = await wi.revenue_attribution(FakeSession(), ORG)
    assert out["totals"]["leads"] == 0
    assert out["by_channel"] == []
    assert out["by_agent"] == []


async def test_revenue_attribution_rows_and_agent_names():
    agent_id = uuid.uuid4()
    rows = [
        ("website", "won", 90, agent_id),
        ("website", "new", 50, agent_id),
        (None, "converted", None, None),
        ("whatsapp", "lost", 10, uuid.uuid4()),
    ]
    session = FakeSession(
        results=[
            FakeResult(rows=rows),
            FakeResult(rows=[(agent_id, "Front Desk")]),
        ]
    )
    out = await wi.revenue_attribution(session, ORG, days=30)
    assert out["window_days"] == 30
    assert out["totals"]["leads"] == 4
    assert out["totals"]["won"] == 2
    assert out["totals"]["win_rate"] == 50.0
    assert out["by_agent"][0]["name"] == "Front Desk"
    channels = {c["channel"] for c in out["by_channel"]}
    assert {"website", "other", "whatsapp"} == channels


async def test_revenue_attribution_broken_db():
    out = await wi.revenue_attribution(BrokenSession(), ORG)
    assert out["totals"]["leads"] == 0


# --------------------------------------------------------------------------- #
# customer 360 / confidence heatmap
# --------------------------------------------------------------------------- #
def _conv(**kw):
    base = dict(
        id=uuid.uuid4(),
        customer_name="Asha",
        customer_email="asha@example.com",
        customer_phone="999",
        channel=SimpleNamespace(value="website"),
        title=None,
        status=SimpleNamespace(value="open"),
        started_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        duration_seconds=60,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _lead(**kw):
    base = dict(
        id=uuid.uuid4(),
        name="Asha Rao",
        email="asha@example.com",
        phone="999",
        company="Acme",
        score=80,
        status=SimpleNamespace(value="qualified"),
        temperature=SimpleNamespace(value="hot"),
        intent="pricing",
        source="website",
        created_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
    )
    base.update(kw)
    return SimpleNamespace(**base)


async def test_customer_360_short_query_and_not_found():
    out = await wi.customer_360(FakeSession(), ORG, "a")
    assert out["found"] is False
    out = await wi.customer_360(FakeSession(), ORG, "nobody@example.com")
    assert out["found"] is False


async def test_customer_360_found_with_lead_and_conversations():
    session = FakeSession(
        results=[
            FakeResult(scalars=[_lead()]),
            FakeResult(scalars=[_conv(), _conv(channel="whatsapp", title="Chat")]),
        ]
    )
    out = await wi.customer_360(session, ORG, "asha")
    assert out["found"] is True
    assert out["profile"]["name"] == "Asha Rao"
    assert out["profile"]["lead_status"] == "qualified"
    assert out["stats"]["conversations"] == 2
    assert out["stats"]["channels"] == ["website", "whatsapp"]
    assert out["timeline"][0]["type"] == "lead"


async def test_customer_360_conversations_only():
    session = FakeSession(results=[FakeResult(), FakeResult(scalars=[_conv()])])
    out = await wi.customer_360(session, ORG, "asha")
    assert out["found"] is True
    assert out["profile"]["company"] is None
    assert out["stats"]["first_seen"] is not None


async def test_confidence_heatmap_not_found():
    out = await wi.confidence_heatmap(FakeSession(), ORG, uuid.uuid4())
    assert out["found"] is False


async def test_confidence_heatmap_turns():
    msgs = [
        SimpleNamespace(
            sender=SimpleNamespace(value="agent"),
            message="Hello, welcome!",
            metadata_={},
        ),
        SimpleNamespace(
            sender="agent",
            message="The price is on our pricing plan page.",
            metadata_={"sources": ["doc1"]},
        ),
        SimpleNamespace(sender="customer", message="thanks", metadata_={}),
        SimpleNamespace(
            sender="agent",
            message="I'm not sure about that?",
            metadata_=None,
        ),
        SimpleNamespace(
            sender="agent", message="Thank you, anything else?", metadata_={}
        ),
    ]
    session = FakeSession(
        results=[FakeResult(scalars=[_conv()]), FakeResult(scalars=msgs)]
    )
    out = await wi.confidence_heatmap(session, ORG, uuid.uuid4())
    assert out["found"] is True
    assert out["turns"] == 4
    phases = {t["phase"] for t in out["timeline"]}
    assert "Greeting" in phases and "Pricing" in phases
    assert out["overall"] > 0
    assert len(out["phases"]) == 6


# --------------------------------------------------------------------------- #
# simulator
# --------------------------------------------------------------------------- #
def test_extract_json_variants():
    assert simulation._extract_json("") is None
    assert simulation._extract_json('{"a": 1}') == {"a": 1}
    assert simulation._extract_json('```json\n{"b": 2}\n```') == {"b": 2}
    assert simulation._extract_json("prefix {bad json} suffix") is None
    assert simulation._extract_json("[1, 2]") is None


def test_simulate_recs_variants():
    ok = [{"verdict": "pass", "label": "Happy", "hallucination": 5, "knowledge": 80}]
    assert simulation._simulate_recs(ok)[0]["title"] == "Agent is ready to publish"
    bad = [{"verdict": "fail", "label": "Angry", "hallucination": 40, "knowledge": 30}]
    titles = {r["title"] for r in simulation._simulate_recs(bad)}
    assert titles == {
        "Fix failing scenarios",
        "Reduce hallucination risk",
        "Improve knowledge usage",
    }


async def test_agent_prompt_missing_and_found():
    assert await simulation._agent_prompt(FakeSession(), ORG, uuid.uuid4()) == (
        None,
        None,
    )
    agent = SimpleNamespace(name="Front Desk")
    cfg = SimpleNamespace(system_prompt="Be helpful")
    session = FakeSession(
        results=[FakeResult(scalars=[agent]), FakeResult(scalars=[cfg])]
    )
    prompt, name = await simulation._agent_prompt(session, ORG, uuid.uuid4())
    assert (prompt, name) == ("Be helpful", "Front Desk")
    session = FakeSession(results=[FakeResult(scalars=[agent]), FakeResult()])
    prompt, name = await simulation._agent_prompt(session, ORG, uuid.uuid4())
    assert prompt is None and name == "Front Desk"


async def test_simulate_agent_not_found():
    out = await wi.simulate(FakeSession(), ORG, uuid.uuid4())
    assert out["error"] == "agent_not_found"


async def test_simulate_provider_offline_falls_back(monkeypatch):
    from app.services import usage_service

    async def no_reservation(*args, **kwargs):
        return None

    monkeypatch.setattr(usage_service, "reserve_ai_call", no_reservation)
    agent = SimpleNamespace(name="Front Desk")
    session = FakeSession(results=[FakeResult(scalars=[agent]), FakeResult()])
    out = await wi.simulate(session, ORG, uuid.uuid4(), scenarios=["happy"])
    assert out["agent_name"] == "Front Desk"
    assert out["generated"] is False
    assert out["summary"]["scenarios"] == 1
    assert out["results"][0]["verdict"] == "fail"


async def test_simulate_with_stub_provider(monkeypatch):
    from app import providers
    from app.services import usage_service

    async def reserve(*args, **kwargs):
        return SimpleNamespace(id=uuid.uuid4())

    async def settle(*args, **kwargs):
        return None

    async def refund(*args, **kwargs):
        return None

    monkeypatch.setattr(usage_service, "reserve_ai_call", reserve)
    monkeypatch.setattr(usage_service, "settle_ai_call", settle)
    monkeypatch.setattr(usage_service, "refund_ai_call", refund)
    monkeypatch.setattr(
        usage_service, "settle_from_response", lambda reservation, resp: {}
    )

    class StubProvider:
        async def chat(self, messages, **kwargs):
            return SimpleNamespace(content="Sorry, I understand. Happy to help!")

    monkeypatch.setattr(providers, "get_provider", lambda: StubProvider())
    agent = SimpleNamespace(name="Front Desk")
    cfg = SimpleNamespace(system_prompt="Be helpful")
    session = FakeSession(
        results=[FakeResult(scalars=[agent]), FakeResult(scalars=[cfg])]
    )
    out = await wi.simulate(session, ORG, uuid.uuid4(), scenarios=["happy", "refund"])
    assert out["generated"] is True
    assert out["summary"]["success_rate"] == 100.0
    assert all(r["verdict"] == "pass" for r in out["results"])


async def test_simulate_provider_error_refunds(monkeypatch):
    from app import providers
    from app.services import usage_service

    refunded = []

    async def reserve(*args, **kwargs):
        return SimpleNamespace(id=uuid.uuid4())

    async def refund(session, reservation):
        refunded.append(reservation)

    monkeypatch.setattr(usage_service, "reserve_ai_call", reserve)
    monkeypatch.setattr(usage_service, "refund_ai_call", refund)

    class BrokenProvider:
        async def chat(self, messages, **kwargs):
            raise RuntimeError("provider down")

    monkeypatch.setattr(providers, "get_provider", lambda: BrokenProvider())
    result = await simulation._simulate_one(
        FakeSession(), ORG, None, "Front Desk", wi.SIM_SCENARIOS[0]
    )
    assert result["verdict"] == "fail"
    assert len(refunded) == 1


def test_package_reexports():
    for name in wi.__all__:
        assert hasattr(wi, name)
    assert len(wi.SIM_SCENARIOS) == 11
    with pytest.raises(AttributeError):
        wi.does_not_exist  # noqa: B018
