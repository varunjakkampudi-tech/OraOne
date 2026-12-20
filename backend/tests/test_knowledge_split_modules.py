"""Knowledge routes split: module ownership + route inventory pins."""

from __future__ import annotations

from app.api.knowledge import bases, documents, helpers, routes

EXPECTED_PATHS = {
    "/api/knowledge-bases",
    "/api/knowledge-bases/{kb_id}",
    "/api/documents/upload",
    "/api/documents",
    "/api/documents/{document_id}",
    "/api/documents/{document_id}/process",
    "/api/documents/{document_id}/chunks",
    "/api/knowledge/stats",
}


def test_endpoint_ownership() -> None:
    assert bases.create_knowledge_base.__module__ == "app.api.knowledge.bases"
    assert documents.upload_document.__module__ == "app.api.knowledge.documents"
    assert helpers._doc_to_read.__module__ == "app.api.knowledge.helpers"
    # Re-exports keep old imports working.
    assert routes.upload_document is documents.upload_document
    assert routes.list_knowledge_bases is bases.list_knowledge_bases


def test_route_inventory_unchanged() -> None:
    paths = {
        route.path
        for module in (bases, documents)
        for route in module.router.routes
        if hasattr(route, "path")
    }
    assert EXPECTED_PATHS <= paths
