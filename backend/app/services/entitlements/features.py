"""Entitlement engine: feature-flag resolution against parent products."""

from __future__ import annotations

import hashlib
import uuid
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.operations import FeatureFlag

from app.services.entitlements.common import _feature_parent
from app.services.entitlements.resolution import get_org_products


# --------------------------------------------------------------------------- #
# Feature-flag resolution (Product → Feature)                                  #
# --------------------------------------------------------------------------- #
def _rollout_bucket(organization_id: uuid.UUID, flag_name: str) -> int:
    """Deterministic 0–99 bucket for an (org, flag) pair."""
    digest = hashlib.sha256(f"{organization_id}:{flag_name}".encode()).hexdigest()
    return int(digest[:8], 16) % 100


def _flag_enabled_for_org(flag: FeatureFlag, organization_id: uuid.UUID) -> bool:
    if not flag.enabled:
        return False
    pct = flag.rollout_percentage if flag.rollout_percentage is not None else 100
    if pct >= 100:
        return True
    if pct <= 0:
        return False
    return _rollout_bucket(organization_id, flag.name) < pct


async def _resolve_raw_features(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, bool]:
    """Resolve feature flags WITHOUT the parent-product gate.

    Precedence: an org-scoped flag row overrides the global flag of the same
    name. Global flags are subject to rollout; explicit org rows are absolute.
    """
    rows = (
        await session.scalars(
            select(FeatureFlag).where(
                (FeatureFlag.organization_id.is_(None))
                | (FeatureFlag.organization_id == organization_id)
            )
        )
    ).all()

    global_flags: dict[str, FeatureFlag] = {}
    org_flags: dict[str, FeatureFlag] = {}
    for f in rows:
        (org_flags if f.organization_id is not None else global_flags)[f.name] = f

    resolved: dict[str, bool] = {}
    for name, f in global_flags.items():
        resolved[name] = _flag_enabled_for_org(f, organization_id)
    for name, f in org_flags.items():
        resolved[name] = bool(f.enabled)  # explicit org override, rollout ignored
    return resolved


async def evaluate_features(
    session: AsyncSession,
    organization_id: uuid.UUID,
    product_enabled: Optional[dict[str, bool]] = None,
) -> dict[str, bool]:
    """Resolve every known feature flag for one org, gated by parent product.

    A feature is enabled only when its own flag is on AND its parent product is
    usable for the org. If ``product_enabled`` (a ``{key: bool}`` map) isn't
    supplied it's computed from the catalog.
    """
    raw = await _resolve_raw_features(session, organization_id)
    if product_enabled is None:
        product_enabled = {
            p["key"]: p["enabled"]
            for p in await get_org_products(session, organization_id)
        }
    gated: dict[str, bool] = {}
    for name, on in raw.items():
        parent = _feature_parent(name)
        # If the parent product exists in the catalog and is disabled, the
        # feature is off regardless of its own flag. Unknown parent ⇒ treat as
        # enabled parent (feature stands alone).
        parent_ok = product_enabled.get(parent, True)
        gated[name] = bool(on and parent_ok)
    return gated
