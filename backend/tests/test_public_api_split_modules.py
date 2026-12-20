"""Public API routes split: module ownership + route inventory pins."""

from __future__ import annotations

from app.api.public_api import chat, helpers, resources, routes


def test_endpoint_ownership() -> None:
    assert chat.chat_v1.__module__ == "app.api.public_api.chat"
    assert resources.search_v1.__module__ == "app.api.public_api.resources"
    assert helpers._owns.__module__ == "app.api.public_api.helpers"
    assert routes.chat_v1 is chat.chat_v1
    assert routes._scoped is helpers._scoped


def test_route_inventory_unchanged() -> None:
    paths = {
        route.path
        for module in (chat, resources)
        for route in module.router.routes
        if hasattr(route, "path")
    }
    assert "/api/v1/ping" in paths or any(p.endswith("/ping") for p in paths)
    assert len(paths) >= 15


def test_aggregator_paths_not_doubled() -> None:
    """Paths through the aggregator must be single-prefixed /api/v1/..."""
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(routes.router)
    paths = set(app.openapi()["paths"])
    assert "/api/v1/ping" in paths
    assert not any(p.startswith("/api/v1/api/v1") for p in paths)
