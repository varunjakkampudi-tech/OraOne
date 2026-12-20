"""Entitlement engine: catalog defaults, feature parents and the snapshot cache."""

from __future__ import annotations

import logging
import time
import uuid
from typing import (
    Any,
    Optional,
)
from fastapi import status
from app.services import cache


log = logging.getLogger("app.entitlements")


# --------------------------------------------------------------------------- #
# Default catalog + Product → Feature map                                      #
# --------------------------------------------------------------------------- #
# (key, slug, name, display_name, description, icon, route_prefix, doc_url,
#  version, default_features, default_enabled, sort_order)
_DEFAULT_PRODUCTS: list[dict[str, Any]] = [
    {
        "key": "ai_platform",
        "slug": "ai-platform",
        "name": "OraOne AI Platform",
        "display_name": "AI Platform",
        "description": (
            "Chat & web AI agents, knowledge base (RAG), workflows, "
            "integrations, CRM and analytics."
        ),
        "icon": "Bot",
        "route_prefix": "/app",
        "documentation_url": "https://docs.oraone.in/ai-platform",
        "version": "2.0.0",
        "default_features": [
            "chat_agents",
            "knowledge_ai",
            "workflow_builder",
            "analytics",
            "crm",
            "lead_scoring",
            "memory",
            "marketplace",
        ],
        "default_enabled": True,
        "sort_order": 0,
    },
]

#: Which product each known feature belongs to (Product → Feature hierarchy).
#: A feature is only usable when BOTH its own flag AND its parent product are on.
#: Features not listed here inherit ``ai_platform`` as their parent.
_FEATURE_PARENT: dict[str, str] = {
    "chat_agents": "ai_platform",
    "memory": "ai_platform",
    "lead_scoring": "ai_platform",
    "analytics": "ai_platform",
    "crm": "ai_platform",
    "marketplace": "ai_platform",
    "workflow_builder": "ai_platform",
    "knowledge_ai": "ai_platform",
    "experimental_models": "ai_platform",
    "ab_testing": "ai_platform",
    "beta_features": "ai_platform",
}
_DEFAULT_PARENT_PRODUCT = "ai_platform"


def _feature_parent(feature_name: str) -> str:
    return _FEATURE_PARENT.get(feature_name, _DEFAULT_PARENT_PRODUCT)


# --------------------------------------------------------------------------- #
# TTL cache for per-org snapshots (pluggable backend)                          #
# --------------------------------------------------------------------------- #
# A snapshot is a fully-resolved, JSON-serialisable dict. The hot path
# (``require_product`` on every request) reads from here; a miss recomputes
# from the DB. Storage sits behind :class:`app.services.cache.CacheBackend` so
# the default in-process dict can be swapped for a distributed backend
# (Redis + pub/sub) without touching call sites. Any mutation invalidates
# affected entries.
_CACHE_TTL_SECONDS = 30.0
_cache: cache.CacheBackend = cache.get_cache_backend()


def _cache_get(organization_id: uuid.UUID) -> Optional[dict[str, Any]]:
    key = str(organization_id)
    value = _cache.get(key)
    if value is None:
        return None
    if _cache.native_ttl:
        # Distributed backend owns expiry; the stored value is the snapshot.
        return value
    expires_at, snapshot = value
    if time.monotonic() >= expires_at:
        _cache.delete(key)
        return None
    return snapshot


def _cache_set(organization_id: uuid.UUID, snapshot: dict[str, Any]) -> None:
    key = str(organization_id)
    if _cache.native_ttl:
        _cache.set(key, snapshot, ttl_seconds=_CACHE_TTL_SECONDS)
    else:
        _cache.set(key, (time.monotonic() + _CACHE_TTL_SECONDS, snapshot))


def invalidate_org(organization_id: uuid.UUID | str) -> None:
    """Drop one org's cached snapshot (org-scoped mutations)."""
    _cache.delete(str(organization_id))


def invalidate_all() -> None:
    """Drop every cached snapshot (platform-wide mutations: products, global flags)."""
    _cache.clear()


_HTTP = status  # alias so ``status`` param names in helpers don't shadow it
