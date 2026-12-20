"""Agent CRUD API — Phase 6.

Replaces the legacy Mongo-backed ``/api/agents`` routes in ``server.py``
with the Postgres system-of-record. All endpoints are:

* Organization-scoped (Phase 5 ``OrgContext`` is the only source of truth).
* Soft-delete aware (``deleted_at``).
* Paginated (``limit`` / ``offset``).
* Searchable (``q`` matches name + description).
* Filterable (``type``, ``status``, ``model``).
* Audit-logged (one record per write).

Implementation split into ``collection`` (list/create/model picker),
``item`` (get/update/delete) and ``helpers``; this module assembles
the router in the original registration order and re-exports the
endpoint functions so existing imports keep working.
"""

from fastapi import APIRouter

from app.api.agents import collection, item
from app.api.agents.collection import (
    create_agent,
    list_agent_models,
    list_agents,
)
from app.api.agents.helpers import (
    _DEFAULT_LANGUAGE,
    _DEFAULT_TEMPERATURE,
    _load_for_org,
    _parse_enum,
    _snapshot,
    _stored_knowledge_base_ids,
    _to_read_model,
    _validate_knowledge_base_ids,
)
from app.api.agents.item import delete_agent, get_agent, update_agent

# No prefix here: the sub-routers carry ``/api/agents`` and this
# FastAPI version applies an including router's prefix to included
# routes, which would double it.
router = APIRouter(tags=["agents"])
router.include_router(collection.router)
router.include_router(item.router)

__all__ = [
    "_DEFAULT_LANGUAGE",
    "_DEFAULT_TEMPERATURE",
    "_load_for_org",
    "_parse_enum",
    "_snapshot",
    "_stored_knowledge_base_ids",
    "_to_read_model",
    "_validate_knowledge_base_ids",
    "create_agent",
    "delete_agent",
    "get_agent",
    "list_agent_models",
    "list_agents",
    "router",
    "update_agent",
]
