"""Agents/workflows routes split: module ownership + route inventory pins."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.agents import collection as agent_collection
from app.api.agents import helpers as agent_helpers
from app.api.agents import item as agent_item
from app.api.agents import routes as agent_routes
from app.api.workflows import definitions, runs, versions
from app.api.workflows import helpers as workflow_helpers
from app.api.workflows import routes as workflow_routes

EXPECTED_AGENT_ROUTES = [
    ({"GET"}, "/api/agents", "list_agents"),
    ({"POST"}, "/api/agents", "create_agent"),
    ({"GET"}, "/api/agents/models", "list_agent_models"),
    ({"GET"}, "/api/agents/{agent_id}", "get_agent"),
    ({"PUT"}, "/api/agents/{agent_id}", "update_agent"),
    ({"DELETE"}, "/api/agents/{agent_id}", "delete_agent"),
]

EXPECTED_WORKFLOW_ROUTES = [
    ({"GET"}, "/api/workflows", "list_workflows"),
    ({"POST"}, "/api/workflows", "create_workflow"),
    ({"GET"}, "/api/workflows/analytics", "workflow_analytics"),
    ({"GET"}, "/api/workflows/{workflow_id}", "get_workflow"),
    ({"PATCH"}, "/api/workflows/{workflow_id}", "update_workflow"),
    ({"DELETE"}, "/api/workflows/{workflow_id}", "delete_workflow"),
    ({"POST"}, "/api/workflows/{workflow_id}/run", "run_workflow"),
    ({"GET"}, "/api/workflows/{workflow_id}/runs", "list_runs"),
    ({"GET"}, "/api/workflows/runs/{run_id}", "get_run"),
    ({"POST"}, "/api/workflows/runs/{run_id}/decision", "decide_run"),
    ({"GET"}, "/api/workflows/{workflow_id}/versions", "list_versions"),
    (
        {"POST"},
        "/api/workflows/{workflow_id}/versions/{version}/rollback",
        "rollback_version",
    ),
]


def _inventory(*modules) -> list:
    return [
        (set(route.methods or []) - {"HEAD"}, route.path, route.endpoint.__name__)
        for module in modules
        for route in module.router.routes
        if hasattr(route, "path")
    ]


def _openapi_paths(router) -> set:
    app = FastAPI()
    app.include_router(router)
    return set(TestClient(app).get("/openapi.json").json()["paths"])


def test_agent_endpoint_ownership() -> None:
    assert agent_collection.create_agent.__module__ == "app.api.agents.collection"
    assert agent_item.update_agent.__module__ == "app.api.agents.item"
    assert agent_helpers._to_read_model.__module__ == "app.api.agents.helpers"
    # Re-exports keep old imports working.
    assert agent_routes.create_agent is agent_collection.create_agent
    assert agent_routes.update_agent is agent_item.update_agent
    assert agent_routes._to_read_model is agent_helpers._to_read_model
    assert (
        agent_routes._validate_knowledge_base_ids
        is agent_helpers._validate_knowledge_base_ids
    )


def test_agent_route_inventory_and_order_unchanged() -> None:
    assert _inventory(agent_collection, agent_item) == EXPECTED_AGENT_ROUTES
    # Aggregator must not double the /api/agents prefix.
    assert _openapi_paths(agent_routes.router) == {
        path for _, path, _ in EXPECTED_AGENT_ROUTES
    }


def test_workflow_endpoint_ownership() -> None:
    assert definitions.create_workflow.__module__ == "app.api.workflows.definitions"
    assert runs.run_workflow.__module__ == "app.api.workflows.runs"
    assert versions.rollback_version.__module__ == "app.api.workflows.versions"
    assert workflow_helpers._materialise_steps.__module__ == (
        "app.api.workflows.helpers"
    )
    # Re-exports keep old imports working.
    assert workflow_routes.create_workflow is definitions.create_workflow
    assert workflow_routes.run_workflow is runs.run_workflow
    assert workflow_routes.rollback_version is versions.rollback_version
    assert workflow_routes._snapshot is workflow_helpers._snapshot


def test_workflow_route_inventory_and_order_unchanged() -> None:
    assert _inventory(definitions, runs, versions) == EXPECTED_WORKFLOW_ROUTES
    assert _openapi_paths(workflow_routes.router) == {
        path for _, path, _ in EXPECTED_WORKFLOW_ROUTES
    }
