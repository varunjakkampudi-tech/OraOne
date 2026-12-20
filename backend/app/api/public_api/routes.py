"""External programmatic API — ``/api/v1`` (R7 Developer Platform).

Authenticated with org-scoped API keys (``Authorization: Bearer sk_ora_…``
or ``X-API-Key: sk_ora_…``), not session JWTs. Every request:

1. resolves + verifies the key,
2. enforces the plan's per-minute rate limit (and records monthly usage),
3. checks the endpoint's required scope.

The surface mirrors the in-app capabilities — chat/RAG, knowledge bases,
documents, websites, search, workflows, widgets, integrations and analytics —
so external developers can build on every OraOne capability programmatically.

Cross-cutting concerns:
* **Idempotency** — centralized middleware uses the shared Redis-backed cache
  (with an explicit single-node fallback when Redis is not configured).
* **Request logging** — handled centrally by the access-log middleware which
  reads ``request.state.api_ctx`` set here.

Implementation split into ``chat``, ``resources`` and ``helpers``;
this module assembles the router and re-exports the endpoint
functions so existing imports keep working.
"""

from fastapi import APIRouter

from app.api.public_api import chat, resources
from app.api.public_api.chat import (
    _estimate_tokens,
    _resolve_agent,
    chat_v1,
    get_conversation_v1,
    list_agents_v1,
    list_conversations_v1,
    ping,
)
from app.api.public_api.helpers import (
    ChatRequest,
    SearchRequest,
    WorkflowRunRequest,
    _extract_key,
    _iso,
    _now,
    _org_wide_only,
    _owns,
    _scoped,
    get_api_key_context,
    require_api_scope,
)
from app.api.public_api.resources import (
    analytics_module_v1,
    analytics_v1,
    list_documents_v1,
    list_integrations_v1,
    list_kbs_v1,
    list_websites_v1,
    list_widgets_v1,
    list_workflows_v1,
    run_workflow_v1,
    search_v1,
    usage_v1,
)

# No prefix here: sub-routers carry "/api/v1" and FastAPI applies an
# including router's prefix to included routes, which would double it.
router = APIRouter(tags=["public-api"])
router.include_router(chat.router)
router.include_router(resources.router)

__all__ = [
    "ChatRequest",
    "SearchRequest",
    "WorkflowRunRequest",
    "_estimate_tokens",
    "_extract_key",
    "_iso",
    "_now",
    "_org_wide_only",
    "_owns",
    "_resolve_agent",
    "_scoped",
    "analytics_module_v1",
    "analytics_v1",
    "chat_v1",
    "get_api_key_context",
    "get_conversation_v1",
    "list_agents_v1",
    "list_conversations_v1",
    "list_documents_v1",
    "list_integrations_v1",
    "list_kbs_v1",
    "list_websites_v1",
    "list_widgets_v1",
    "list_workflows_v1",
    "ping",
    "require_api_scope",
    "router",
    "run_workflow_v1",
    "search_v1",
    "usage_v1",
]
