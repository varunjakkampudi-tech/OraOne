"""Integrations Platform API (Phase 10).

OraOne as the central AI layer over business apps: connect external
providers (Google Drive, Gmail, Slack, Notion, GitHub, Jira, …), sync
their content into a Knowledge Base, and let chat answer from it.

Endpoints
---------
* ``GET    /api/integrations``                  — catalog + per-org status
* ``GET    /api/integrations/{id}``             — one connected integration
* ``POST   /api/integrations/connect``          — connect (OAuth or mock)
* ``GET    /api/integrations/oauth/callback``   — OAuth redirect target
* ``POST   /api/integrations/{id}/sync``        — trigger a sync (background)
* ``DELETE /api/integrations/{id}``             — disconnect + purge docs
* ``GET    /api/integrations/{id}/jobs``        — recent sync jobs
* ``GET    /api/integrations/{id}/logs``        — recent sync logs

Tenant-safe: every read/write is scoped to the caller's organization.
Secrets are encrypted at rest and never returned in responses.

The implementation lives in this package's modules (common, catalog,
oauth, sync, management); this package re-exports every name the former
single module exposed so existing imports keep working.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import sys
import time
import types
import uuid
from typing import Any, Optional

import jwt as jose_jwt
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import RedirectResponse
from jwt.exceptions import InvalidTokenError as JWTError
from sqlalchemy import (
    delete,
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

# Submodules are imported in endpoint-registration order so the router
# keeps the exact route order of the former single module.
from app.api.integrations.routes import common as _common_module
from app.api.integrations.routes import catalog as _catalog_module
from app.api.integrations.routes import oauth as _oauth_module
from app.api.integrations.routes import sync as _sync_module
from app.api.integrations.routes import management as _management_module
from app.api.integrations.routes.catalog import (
    get_integration,
    list_integrations,
)
from app.api.integrations.routes.common import (
    _LIVE_STATUSES,
    _SETUP_MESSAGES,
    _WEBHOOK_SETUP_MESSAGE,
    _by_provider,
    _catalog_item,
    _integration_for_org,
    _not_configured_detail,
    _setup_message,
    log,
    router,
)
from app.api.integrations.routes.management import (
    disconnect_integration,
    integration_analytics,
    integration_health,
    list_jobs,
    list_logs,
    refresh_integration,
)
from app.api.integrations.routes.oauth import (
    _NONCE_COOKIE,
    _NONCE_COOKIE_PATH,
    _STATE_ALG,
    _STATE_TTL_SECONDS,
    _STUDIO_INTEGRATIONS_PATH,
    _connection_mode,
    _cookie_secure,
    _frontend_url,
    _nonce_hash,
    _state_secret,
    connect_integration,
    google_oauth_callback,
    issue_oauth_state,
    verify_oauth_state,
)
from app.api.integrations.routes.sync import (
    _seed_manifest,
    browse_integration,
    get_selection,
    list_synced_items,
    remove_synced_items,
    set_selection,
    trigger_sync,
)
from app.connectors import registry
from app.connectors.base import ConnectorError
from app.core import crypto
from app.database.models.document import Document
from app.database.models.document_chunk import DocumentChunk
from app.database.models.integration import (
    ConnectionType,
    Integration,
    IntegrationStatus,
)
from app.database.models.integration_document import (
    IntegrationDocStatus,
    IntegrationDocument,
)
from app.database.models.project import Project
from app.database.models.sync_job import (
    SyncJob,
    SyncJobStatus,
    SyncTrigger,
)
from app.database.models.sync_log import SyncLog
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
    require_role,
)
from app.middleware.project_context import (
    ProjectContext,
    get_current_project,
)
from app.schemas.integrations import (
    BrowseResponse,
    ConnectRequest,
    ConnectResponse,
    IntegrationAnalytics,
    IntegrationCatalogEntry,
    IntegrationCatalogResponse,
    IntegrationHealth,
    IntegrationRead,
    ProviderCatalogItem,
    SelectionPayload,
    SyncedItemRead,
    SyncedItemsResponse,
    SyncJobListResponse,
    SyncJobRead,
    SyncLogListResponse,
    SyncLogRead,
)
from app.services import oauth_service
from app.services.audit import audit
from app.services.cache import get_shared_cache
from app.services.sync_service import run_sync

_SUBMODULES = (
    _common_module,
    _catalog_module,
    _oauth_module,
    _sync_module,
    _management_module,
)


class _IntegrationsRoutesModule(types.ModuleType):
    """Propagate attribute sets to submodules.

    Callers and tests patch names on ``app.api.integrations.routes``
    (e.g. ``audit``); the functions that call those names live in
    submodules and resolve them from their own module globals, so a
    patch on the package must reach them.
    """

    def __setattr__(self, name: str, value: Any) -> None:
        super().__setattr__(name, value)
        for module in _SUBMODULES:
            if hasattr(module, name):
                setattr(module, name, value)

    def __delattr__(self, name: str) -> None:
        super().__delattr__(name)
        for module in _SUBMODULES:
            if hasattr(module, name):
                delattr(module, name)


sys.modules[__name__].__class__ = _IntegrationsRoutesModule

__all__ = [
    "APIRouter",
    "AsyncSession",
    "BackgroundTasks",
    "BrowseResponse",
    "ConnectRequest",
    "ConnectResponse",
    "ConnectionType",
    "ConnectorError",
    "Depends",
    "Document",
    "DocumentChunk",
    "HTTPException",
    "Integration",
    "IntegrationAnalytics",
    "IntegrationCatalogEntry",
    "IntegrationCatalogResponse",
    "IntegrationDocStatus",
    "IntegrationDocument",
    "IntegrationHealth",
    "IntegrationRead",
    "IntegrationStatus",
    "JWTError",
    "Optional",
    "OrgContext",
    "Project",
    "ProjectContext",
    "ProviderCatalogItem",
    "Query",
    "RedirectResponse",
    "Request",
    "Response",
    "SelectionPayload",
    "SyncJob",
    "SyncJobListResponse",
    "SyncJobRead",
    "SyncJobStatus",
    "SyncLog",
    "SyncLogListResponse",
    "SyncLogRead",
    "SyncTrigger",
    "SyncedItemRead",
    "SyncedItemsResponse",
    "_LIVE_STATUSES",
    "_NONCE_COOKIE",
    "_NONCE_COOKIE_PATH",
    "_SETUP_MESSAGES",
    "_STATE_ALG",
    "_STATE_TTL_SECONDS",
    "_STUDIO_INTEGRATIONS_PATH",
    "_WEBHOOK_SETUP_MESSAGE",
    "_by_provider",
    "_catalog_item",
    "_connection_mode",
    "_cookie_secure",
    "_frontend_url",
    "_integration_for_org",
    "_nonce_hash",
    "_not_configured_detail",
    "_seed_manifest",
    "_setup_message",
    "_state_secret",
    "audit",
    "browse_integration",
    "connect_integration",
    "crypto",
    "delete",
    "disconnect_integration",
    "func",
    "get_current_organization",
    "get_current_project",
    "get_db",
    "get_integration",
    "get_selection",
    "get_shared_cache",
    "google_oauth_callback",
    "hashlib",
    "hmac",
    "integration_analytics",
    "integration_health",
    "issue_oauth_state",
    "jose_jwt",
    "list_integrations",
    "list_jobs",
    "list_logs",
    "list_synced_items",
    "log",
    "logging",
    "oauth_service",
    "os",
    "refresh_integration",
    "registry",
    "remove_synced_items",
    "require_role",
    "router",
    "run_sync",
    "secrets",
    "select",
    "set_selection",
    "status",
    "time",
    "trigger_sync",
    "uuid",
    "verify_oauth_state",
]
