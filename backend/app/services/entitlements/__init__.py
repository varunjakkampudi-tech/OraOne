"""Entitlement engine — the platform's authorization foundation.

Single source of truth for **what a given organization is allowed to use** at
runtime, resolved through one path so every caller agrees:

    Product catalog  →  per-org override  →  lifecycle status  →  effective access
    Feature flags    →  parent product    →  org override / rollout  →  effective

Design principles (Phase 1.5 hardening):

* **Fail-closed.** An *unknown* product or feature resolves to **denied**, not
  allowed. Only explicitly public routes bypass entitlement. Known catalog
  products that simply have no per-org override fall back to their
  ``default_enabled`` (this is a *known* default, not a fail-open).
* **Lifecycle-aware.** Products move through ``coming_soon → preview → beta →
  ga → deprecated`` plus ``maintenance`` / ``internal`` / ``disabled``. Only
  :data:`ProductStatus.USABLE` states grant access.
* **Cached.** The per-org entitlement snapshot is memoised in-process with a
  short TTL so the hot path (every guarded request) doesn't hit the DB. All
  mutations invalidate the cache.
* **Deterministic rollout.** A percentage rollout enables a stable subset of
  orgs (hash of org id), never flickering per request.

Runtime enforcement:
  * :func:`require_product` — 403 (denied) / 503 (maintenance) / 403 (coming soon).
  * :func:`require_feature` — 403 unless a feature (and its parent product) is on.

Implementation lives in this package's modules (common, catalog, resolution, features, snapshot, guards);
this package re-exports every name the former single module defined
so existing imports keep working.
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from typing import (
    Any,
    Optional,
)
from fastapi import (
    Depends,
    HTTPException,
    status,
)
from sqlalchemy import (
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.operations import FeatureFlag
from app.database.models.organization_entitlement import OrganizationEntitlement
from app.database.models.product import (
    Product,
    ProductStatus,
    ProductVisibility,
)
from app.database.rls import (
    RLSContext,
    scoped_rls_context,
)
from app.database.session import get_db
from app.middleware.org_context import (
    OrgContext,
    get_current_organization,
)
from app.services import cache
from app.services import metrics

from app.services.entitlements.common import (
    log,
    _DEFAULT_PRODUCTS,
    _FEATURE_PARENT,
    _DEFAULT_PARENT_PRODUCT,
    _feature_parent,
    _CACHE_TTL_SECONDS,
    _cache,
    _cache_get,
    _cache_set,
    invalidate_org,
    invalidate_all,
    _HTTP,
)
from app.services.entitlements.catalog import (
    _seed_missing_products,
    _seed_missing_products_inner,
    list_products,
    get_product,
    product_to_dict,
    set_product,
)
from app.services.entitlements.resolution import (
    status_is_usable,
    _effective_product_enabled,
    _load_overrides,
    get_org_products,
    set_org_entitlement,
    entitlement_overview,
)
from app.services.entitlements.features import (
    _rollout_bucket,
    _flag_enabled_for_org,
    _resolve_raw_features,
    evaluate_features,
)
from app.services.entitlements.snapshot import (
    _build_snapshot,
    get_cached_snapshot,
    entitlements_snapshot,
    record_access_request,
)
from app.services.entitlements.guards import (
    require_product,
    require_feature,
)

__all__ = [
    "log",
    "_DEFAULT_PRODUCTS",
    "_FEATURE_PARENT",
    "_DEFAULT_PARENT_PRODUCT",
    "_feature_parent",
    "_CACHE_TTL_SECONDS",
    "_cache",
    "_cache_get",
    "_cache_set",
    "invalidate_org",
    "invalidate_all",
    "_seed_missing_products",
    "_seed_missing_products_inner",
    "list_products",
    "get_product",
    "product_to_dict",
    "set_product",
    "status_is_usable",
    "_effective_product_enabled",
    "_load_overrides",
    "get_org_products",
    "set_org_entitlement",
    "entitlement_overview",
    "_rollout_bucket",
    "_flag_enabled_for_org",
    "_resolve_raw_features",
    "evaluate_features",
    "_build_snapshot",
    "get_cached_snapshot",
    "entitlements_snapshot",
    "record_access_request",
    "_HTTP",
    "require_product",
    "require_feature",
    "hashlib",
    "logging",
    "time",
    "uuid",
    "Any",
    "Optional",
    "Depends",
    "HTTPException",
    "status",
    "func",
    "select",
    "AsyncSession",
    "FeatureFlag",
    "OrganizationEntitlement",
    "Product",
    "ProductStatus",
    "ProductVisibility",
    "RLSContext",
    "scoped_rls_context",
    "get_db",
    "OrgContext",
    "get_current_organization",
    "cache",
    "metrics",
]
