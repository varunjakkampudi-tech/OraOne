"""Global feature-flag catalogue (organization_id NULL rows)."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.operations import FeatureFlag
from app.services.platform_admin.common import log


# --------------------------------------------------------------------------- #
# Feature flags (global == organization_id NULL)                              #
# --------------------------------------------------------------------------- #
_DEFAULT_FLAGS = [
    ("chat_agents", "Chat Agents", "Enable web/chat AI agents."),
    ("memory", "Cross-channel Memory", "Shared visitor memory across channels."),
    ("lead_scoring", "Lead Scoring", "Automatic AI lead qualification."),
    ("analytics", "Analytics", "Customer-facing analytics dashboards."),
    ("crm", "CRM", "Built-in leads CRM."),
    ("marketplace", "Marketplace", "AI agent + integration marketplace."),
    ("workflow_builder", "Workflow Builder", "Visual automation builder."),
    ("knowledge_ai", "Knowledge AI", "RAG knowledge base & retrieval."),
    ("experimental_models", "Experimental Models", "Access to preview LLMs."),
    ("ab_testing", "A/B Testing", "Experiment framework for agents."),
    ("beta_features", "Beta Features", "Opt-in beta surface."),
]


async def list_feature_flags(session: AsyncSession) -> list[dict[str, Any]]:
    try:
        existing = (
            await session.scalars(
                select(FeatureFlag).where(FeatureFlag.organization_id.is_(None))
            )
        ).all()
    except Exception as e:
        log.warning("feature flag list failed: %s", e)
        existing = []
    by_name = {f.name: f for f in existing}

    # Seed any missing defaults so the console always has the full catalogue.
    created = False
    for name, label, desc in _DEFAULT_FLAGS:
        if name not in by_name:
            flag = FeatureFlag(
                organization_id=None,
                name=name,
                description=f"{label} — {desc}",
                enabled=True,
                environment="production",
                rollout_percentage=100,
            )
            session.add(flag)
            by_name[name] = flag
            created = True
    if created:
        try:
            await session.commit()
        except Exception:
            await session.rollback()

    out = []
    for name, label, desc in _DEFAULT_FLAGS:
        f = by_name.get(name)
        out.append(
            {
                "id": str(f.id) if f is not None and getattr(f, "id", None) else None,
                "key": name,
                "label": label,
                "description": desc,
                "enabled": bool(f.enabled) if f is not None else True,
                "rollout_percentage": int(f.rollout_percentage)
                if f is not None
                else 100,
                "environment": f.environment if f is not None else "production",
            }
        )
    # Append any non-default custom global flags too.
    for f in existing:
        if f.name not in {d[0] for d in _DEFAULT_FLAGS}:
            out.append(
                {
                    "id": str(f.id),
                    "key": f.name,
                    "label": f.name.replace("_", " ").title(),
                    "description": f.description or "",
                    "enabled": bool(f.enabled),
                    "rollout_percentage": int(f.rollout_percentage),
                    "environment": f.environment,
                }
            )
    return out


async def set_feature_flag(
    session: AsyncSession,
    key: str,
    *,
    enabled: Optional[bool] = None,
    rollout_percentage: Optional[int] = None,
    admin_user_id: Optional[uuid.UUID] = None,
) -> dict[str, Any]:
    flag = await session.scalar(
        select(FeatureFlag).where(
            FeatureFlag.organization_id.is_(None), FeatureFlag.name == key
        )
    )
    if flag is None:
        label = next(
            (l for k, l, _ in _DEFAULT_FLAGS if k == key), key.replace("_", " ").title()
        )
        flag = FeatureFlag(
            organization_id=None,
            name=key,
            description=label,
            enabled=True,
            environment="production",
            rollout_percentage=100,
        )
        session.add(flag)
    if enabled is not None:
        flag.enabled = bool(enabled)
    if rollout_percentage is not None:
        flag.rollout_percentage = max(0, min(100, int(rollout_percentage)))
    if admin_user_id is not None:
        flag.updated_by_user_id = admin_user_id
    await session.commit()
    await session.refresh(flag)
    # A global feature-flag change alters every org's resolved features.
    from app.services import entitlements as _ent

    _ent.invalidate_all()
    return {
        "id": str(flag.id),
        "key": flag.name,
        "enabled": bool(flag.enabled),
        "rollout_percentage": int(flag.rollout_percentage),
        "environment": flag.environment,
    }
