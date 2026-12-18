"""Non-UI hardening: production API docs off, free-plan API cap, idempotency
key reuse with a different body refused (422) through a real HTTP stack."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.middleware import idempotency as idem_module
from app.middleware.idempotency import idempotency_middleware
from app.services import billing_service
from app.services.cache import InProcessCacheBackend

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _docs_urls(environment: str) -> dict:
    env = {
        **os.environ,
        "ENVIRONMENT": environment,
        "JWT_SECRET_KEY": "test-only-secret-key-at-least-32-chars-long",
        # Production-like imports fail closed without exact CORS origins.
        "CORS_ORIGINS": "https://oraone.in",
    }
    code = (
        "import json; from server import app; "
        "print(json.dumps({'docs': app.docs_url, 'redoc': app.redoc_url, "
        "'openapi': app.openapi_url}))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("environment", ["production", "staging", "unknown-value"])
def test_api_docs_are_not_served_in_production_like_environments(environment):
    assert _docs_urls(environment) == {"docs": None, "redoc": None, "openapi": None}


def test_api_docs_stay_available_in_development():
    assert _docs_urls("development") == {
        "docs": "/docs",
        "redoc": "/redoc",
        "openapi": "/openapi.json",
    }


def test_free_beta_plan_has_a_real_api_rate_cap():
    free = next(
        plan for plan in billing_service.PLAN_CATALOGUE if plan["code"].value == "free"
    )
    # 0 would refuse every marketed REST API call as "not on your plan".
    assert free["limits"]["api_rpm"] == 30


@pytest.fixture
def idempotent_client(monkeypatch):
    shared = InProcessCacheBackend()
    monkeypatch.setattr(idem_module, "_cache", lambda: shared)
    app = FastAPI()
    executions: list[dict] = []

    @app.middleware("http")
    async def _mw(request, call_next):
        return await idempotency_middleware(request, call_next)

    @app.post("/api/things")
    async def create(request: Request):
        body = await request.json()
        executions.append(body)
        return {"created": body, "n": len(executions)}

    @app.put("/api/things")
    async def replace(request: Request):
        body = await request.json()
        executions.append(body)
        return {"replaced": body, "n": len(executions)}

    return TestClient(app), executions


def test_same_key_same_body_replays_and_body_reaches_handler(idempotent_client):
    client, executions = idempotent_client
    headers = {"Idempotency-Key": "key-1"}
    first = client.post("/api/things", json={"name": "a"}, headers=headers)
    second = client.post("/api/things", json={"name": "a"}, headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == {"created": {"name": "a"}, "n": 1}
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert executions == [{"name": "a"}]


def test_same_key_different_body_is_422_not_a_replay(idempotent_client):
    client, executions = idempotent_client
    headers = {"Idempotency-Key": "key-2"}
    assert (
        client.post("/api/things", json={"name": "a"}, headers=headers).status_code
        == 200
    )
    refused = client.post("/api/things", json={"name": "b"}, headers=headers)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert executions == [{"name": "a"}]


def test_same_key_different_method_is_a_different_operation(idempotent_client):
    client, executions = idempotent_client
    headers = {"Idempotency-Key": "key-3"}
    assert (
        client.post("/api/things", json={"name": "a"}, headers=headers).status_code
        == 200
    )
    replaced = client.put("/api/things", json={"name": "a"}, headers=headers)
    assert replaced.status_code == 200
    assert replaced.json() == {"replaced": {"name": "a"}, "n": 2}
    assert len(executions) == 2
