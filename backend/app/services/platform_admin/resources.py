"""Generic cross-tenant resource lister for list-style admin pages."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import Select, String, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.api_key import ApiKey
from app.database.models.integration import Integration
from app.database.models.knowledge_base import KnowledgeBase
from app.database.models.lead import Lead
from app.database.models.organization import Organization
from app.database.models.project import Project
from app.database.models.user import User
from app.database.models.widget import Widget
from app.database.models.workflow import Workflow
from app.services.platform_admin.common import log


# --------------------------------------------------------------------------- #
# Generic cross-tenant resource lister                                        #
# --------------------------------------------------------------------------- #
async def list_resource(
    session: AsyncSession, kind: str, q: Optional[str] = None, limit: int = 50
) -> dict[str, Any]:
    """Power the many list-style admin pages from one place."""
    limit = min(limit, 200)
    like = f"%{q.strip()}%" if q else None

    async def _rows(stmt):
        try:
            return (await session.execute(stmt)).all()
        except Exception as e:
            log.warning("list_resource(%s) failed: %s", kind, e)
            return []

    if kind == "agents":
        stmt: Select[Any] = (
            select(
                Agent.id,
                Agent.name,
                cast(Agent.type, String),
                cast(Agent.status, String),
                Agent.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == Agent.organization_id)
            .where(Agent.deleted_at.is_(None))
            .order_by(Agent.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(Agent.name.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "type": r[2],
                "status": r[3],
                "created_at": r[4].isoformat() if r[4] else None,
                "organization_name": r[5],
            }
            for r in rows
        ]

    elif kind == "workspaces":
        stmt = (
            select(
                Project.id,
                Project.name,
                cast(Project.status, String),
                Project.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == Project.organization_id)
            .where(Project.deleted_at.is_(None))
            .order_by(Project.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(Project.name.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "status": r[2],
                "created_at": r[3].isoformat() if r[3] else None,
                "organization_name": r[4],
            }
            for r in rows
        ]

    elif kind == "leads":
        stmt = (
            select(
                Lead.id,
                Lead.name,
                Lead.email,
                cast(Lead.status, String),
                Lead.score,
                Lead.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == Lead.organization_id)
            .where(Lead.deleted_at.is_(None))
            .order_by(Lead.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(or_(Lead.name.ilike(like), Lead.email.ilike(like)))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "email": r[2],
                "status": r[3],
                "score": r[4],
                "created_at": r[5].isoformat() if r[5] else None,
                "organization_name": r[6],
            }
            for r in rows
        ]

    elif kind == "knowledge":
        stmt = (
            select(
                KnowledgeBase.id,
                KnowledgeBase.name,
                cast(KnowledgeBase.status, String),
                KnowledgeBase.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == KnowledgeBase.organization_id)
            .where(KnowledgeBase.deleted_at.is_(None))
            .order_by(KnowledgeBase.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(KnowledgeBase.name.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "status": r[2],
                "created_at": r[3].isoformat() if r[3] else None,
                "organization_name": r[4],
            }
            for r in rows
        ]

    elif kind == "workflows":
        stmt = (
            select(
                Workflow.id,
                Workflow.name,
                cast(Workflow.status, String),
                Workflow.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == Workflow.organization_id)
            .where(Workflow.deleted_at.is_(None))
            .order_by(Workflow.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(Workflow.name.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "status": r[2],
                "created_at": r[3].isoformat() if r[3] else None,
                "organization_name": r[4],
            }
            for r in rows
        ]

    elif kind == "integrations":
        stmt = (
            select(
                Integration.id,
                Integration.provider,
                cast(Integration.type, String),
                cast(Integration.status, String),
                Integration.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == Integration.organization_id)
            .order_by(Integration.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(Integration.provider.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "type": r[2],
                "status": r[3],
                "created_at": r[4].isoformat() if r[4] else None,
                "organization_name": r[5],
            }
            for r in rows
        ]

    elif kind == "api_keys":
        stmt = (
            select(
                ApiKey.id,
                ApiKey.name,
                ApiKey.prefix,
                ApiKey.last_used_at,
                ApiKey.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == ApiKey.organization_id)
            .where(ApiKey.deleted_at.is_(None))
            .order_by(ApiKey.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(ApiKey.name.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "prefix": r[2],
                "last_used_at": r[3].isoformat() if r[3] else None,
                "created_at": r[4].isoformat() if r[4] else None,
                "organization_name": r[5],
            }
            for r in rows
        ]

    elif kind == "channels":
        stmt = (
            select(
                Widget.id,
                Widget.name,
                Widget.widget_type,
                Widget.status,
                Widget.created_at,
                Organization.name,
            )
            .outerjoin(Organization, Organization.id == Widget.organization_id)
            .where(Widget.deleted_at.is_(None))
            .order_by(Widget.created_at.desc())
            .limit(limit)
        )
        if like:
            stmt = stmt.where(Widget.name.ilike(like))
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[1],
                "type": r[2],
                "status": r[3],
                "created_at": r[4].isoformat() if r[4] else None,
                "organization_name": r[5],
            }
            for r in rows
        ]

    elif kind == "users":
        stmt = (
            select(
                User.id,
                User.email,
                User.full_name,
                cast(User.status, String),
                User.last_login_at,
                User.created_at,
            )
            .order_by(User.created_at.desc())
            .limit(limit)
        )
        if like and q:
            stmt = stmt.where(
                or_(
                    User.email.ilike(like),
                    User.full_name.ilike(like),
                    cast(User.id, String) == q.strip(),
                )
            )
        rows = await _rows(stmt)
        items = [
            {
                "id": str(r[0]),
                "name": r[2] or r[1],
                "email": r[1],
                "status": r[3],
                "last_login_at": r[4].isoformat() if r[4] else None,
                "created_at": r[5].isoformat() if r[5] else None,
            }
            for r in rows
        ]

    else:
        return {"items": [], "kind": kind, "supported": False}

    return {"items": items, "kind": kind, "supported": True, "count": len(items)}
