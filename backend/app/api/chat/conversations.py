"""Conversation CRUD, assignment, export and sharing endpoints."""

from __future__ import annotations
import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import Depends, HTTPException, Query, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.conversation_folder import ConversationFolder
from app.database.models.message import Message
from app.database.models.organization_member import MemberStatus, OrganizationMember
from app.database.models.webhook import WebhookEventType
from app.database.session import get_db
from app.middleware.org_context import OrgContext, get_current_organization
from app.core.permissions import Permission
from app.middleware.org_context import require_permission
from app.schemas.chat import (
    ChatConversationOut,
    ConversationAssign,
    ConversationCreate,
    ConversationPatch,
    ConversationRename,
    ShareResult,
)
from app.services.agent_runtime import AgentRuntime, sender_to_role
from app.services import share_links, webhook_outbox
from app.services.token_service import hash_token
from app.services.search_terms import ilike
from fastapi import APIRouter
from app.api.chat.helpers import _audit, _load_thread, _visible_to

router = APIRouter(prefix="/api/conversations", tags=["chat"])

# Statuses that end a conversation. Entering one of these from any other
# status is the ``conversation.finished`` webhook transition; moving
# between terminal statuses (or re-saving the same one) does not re-fire,
# while reopening and finishing again does.
_FINISHED_STATUSES = frozenset(
    {
        ConversationStatus.completed,
        ConversationStatus.failed,
        ConversationStatus.lost,
    }
)


@router.post(
    "",
    response_model=ChatConversationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def create_conversation(
    payload: ConversationCreate,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Conversation:
    runtime = AgentRuntime(session, ctx)
    agent = await runtime.load_agent(payload.agent_id)
    if agent is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Agent not found in your organization."
        )

    conv = Conversation(
        organization_id=ctx.organization_id,
        agent_id=payload.agent_id,
        user_id=ctx.user_id,
        channel=ConversationChannel.chat,
        status=ConversationStatus.active,
        title=payload.title or "New Conversation",
        started_at=datetime.now(timezone.utc),
    )
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    _audit(
        "create",
        ctx,
        resource_id=str(conv.id),
        meta={"agent_id": str(payload.agent_id)},
    )
    return conv


@router.get("", response_model=list[ChatConversationOut])
async def list_conversations(
    agent_id: Optional[uuid.UUID] = Query(default=None),
    folder_id: Optional[uuid.UUID] = Query(default=None),
    q: Optional[str] = Query(
        default=None, max_length=200, description="Search title + message content."
    ),
    archived: Optional[bool] = Query(
        default=None, description="Filter by archived flag; omit for all."
    ),
    favorite: Optional[bool] = Query(default=None),
    pinned: Optional[bool] = Query(default=None),
    sort: str = Query(default="recent", pattern="^(recent|created|title)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> list[Conversation]:
    q_stmt = (
        select(Conversation)
        .where(Conversation.organization_id == ctx.organization_id)
        .where(_visible_to(ctx))
        .where(Conversation.deleted_at.is_(None))
    )
    if agent_id is not None:
        q_stmt = q_stmt.where(Conversation.agent_id == agent_id)
    if folder_id is not None:
        q_stmt = q_stmt.where(Conversation.folder_id == folder_id)
    if archived is not None:
        q_stmt = q_stmt.where(Conversation.is_archived.is_(archived))
    if favorite is not None:
        q_stmt = q_stmt.where(Conversation.is_favorite.is_(favorite))
    if pinned is not None:
        q_stmt = q_stmt.where(Conversation.is_pinned.is_(pinned))
    if q and q.strip():
        # Match the thread title OR any message body inside the thread.
        # Wildcards in the query are literal (see search_terms).
        msg_match = exists().where(
            (Message.conversation_id == Conversation.id) & ilike(Message.message, q)
        )
        q_stmt = q_stmt.where(or_(ilike(Conversation.title, q), msg_match))

    if sort == "created":
        q_stmt = q_stmt.order_by(
            Conversation.is_pinned.desc(),
            Conversation.created_at.desc(),
            Conversation.id.desc(),
        )
    elif sort == "title":
        q_stmt = q_stmt.order_by(
            Conversation.is_pinned.desc(),
            Conversation.title.asc(),
            Conversation.id.asc(),
        )
    else:  # recent — last activity first, falling back to created_at
        q_stmt = q_stmt.order_by(
            Conversation.is_pinned.desc(),
            func.coalesce(Conversation.last_message_at, Conversation.created_at).desc(),
            Conversation.id.desc(),
        )

    q_stmt = q_stmt.limit(limit).offset(offset)
    return list((await session.scalars(q_stmt)).all())


@router.get("/{conversation_id}", response_model=ChatConversationOut)
async def get_conversation(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Conversation:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return conv


@router.put(
    "/{conversation_id}",
    response_model=ChatConversationOut,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationRename,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Conversation:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    conv.title = payload.title
    await session.commit()
    await session.refresh(conv)
    _audit("update", ctx, resource_id=str(conv.id), meta={"title": payload.title})
    return conv


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def delete_conversation(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Response:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    conv.deleted_at = datetime.now(timezone.utc)
    await session.commit()
    _audit("delete", ctx, resource_id=str(conversation_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{conversation_id}",
    response_model=ChatConversationOut,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def patch_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationPatch,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Conversation:
    """Flexible partial update: pin/archive/favorite, move to folder,
    set tags, rename, or change status — any subset in one call."""
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")

    changed: dict = {}
    if payload.title is not None:
        conv.title = payload.title
        changed["title"] = payload.title
    if payload.is_pinned is not None:
        conv.is_pinned = payload.is_pinned
        changed["is_pinned"] = payload.is_pinned
    if payload.is_archived is not None:
        conv.is_archived = payload.is_archived
        changed["is_archived"] = payload.is_archived
    if payload.is_favorite is not None:
        conv.is_favorite = payload.is_favorite
        changed["is_favorite"] = payload.is_favorite
    if payload.tags is not None:
        # Normalise: trim, drop blanks, dedupe, cap length.
        cleaned = []
        for t in payload.tags:
            t = (t or "").strip()[:40]
            if t and t not in cleaned:
                cleaned.append(t)
        conv.tags = cleaned[:20]
        changed["tags"] = conv.tags
    previous_status = conv.status
    if payload.status is not None:
        try:
            conv.status = ConversationStatus(payload.status)
            changed["status"] = payload.status
        except ValueError as e:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, f"Invalid status: {payload.status}"
            ) from e
    if payload.clear_folder:
        conv.folder_id = None
        changed["folder_id"] = None
    elif payload.folder_id is not None:
        folder = await session.scalar(
            select(ConversationFolder)
            .where(ConversationFolder.id == payload.folder_id)
            .where(ConversationFolder.organization_id == ctx.organization_id)
            .where(ConversationFolder.user_id == ctx.user_id)
        )
        if folder is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Folder not found.")
        conv.folder_id = folder.id
        changed["folder_id"] = str(folder.id)

    if conv.status in _FINISHED_STATUSES and previous_status not in _FINISHED_STATUSES:
        # Same transaction as the status change: the event exists only if
        # the finish actually committed. Ids and statuses only.
        webhook_outbox.enqueue(
            session,
            organization_id=conv.organization_id,
            event=WebhookEventType.CONVERSATION_FINISHED,
            data={
                "conversation_id": str(conv.id) if conv.id is not None else None,
                "agent_id": str(conv.agent_id) if conv.agent_id is not None else None,
                "channel": conv.channel.value if conv.channel is not None else None,
                "status": conv.status.value if conv.status is not None else None,
                "previous_status": (
                    previous_status.value if previous_status is not None else None
                ),
            },
        )
    await session.commit()
    await session.refresh(conv)
    _audit("update", ctx, resource_id=str(conv.id), meta=changed)
    return conv


# ──────────────────────── assignment ───────────────────────────


@router.post(
    "/{conversation_id}/assign",
    response_model=ChatConversationOut,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def assign_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationAssign,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> Conversation:
    """Assign this conversation to a teammate, or unassign with ``null``.

    Access follows the rest of this surface: the caller must own the thread
    in their organization (``_load_thread``), so a conversation belonging to
    someone else answers 404. The assignee must be an active member of the
    conversation's organization — the same membership check escalation
    assignment uses. Assignment records who is responsible for follow-up;
    it does not widen read access, which stays owner-scoped.
    """
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    if payload.user_id is not None:
        member = await session.scalar(
            select(OrganizationMember.id)
            .where(OrganizationMember.organization_id == conv.organization_id)
            .where(OrganizationMember.user_id == payload.user_id)
            .where(OrganizationMember.status == MemberStatus.active)
            .where(OrganizationMember.deleted_at.is_(None))
        )
        if member is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Assignee is not an active member of this organization.",
            )
    conv.assigned_to = payload.user_id
    await session.commit()
    await session.refresh(conv)
    _audit(
        "assigned" if payload.user_id is not None else "unassigned",
        ctx,
        resource_id=str(conv.id),
        meta={"assigned_to": str(payload.user_id) if payload.user_id else None},
    )
    return conv


# ───────────────────────── export ──────────────────────────────


@router.get("/{conversation_id}/export")
async def export_conversation(
    conversation_id: uuid.UUID,
    format: str = Query(default="markdown", pattern="^(markdown|json)$"),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
):
    """Download a transcript as Markdown or JSON."""
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    rows = list(
        (
            await session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc())
            )
        ).all()
    )
    title = conv.title or "Conversation"
    _audit("export", ctx, resource_id=str(conversation_id), meta={"format": format})

    if format == "json":
        body = {
            "title": title,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "messages": [
                {
                    "role": sender_to_role(m.sender),
                    "content": m.message,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in rows
            ],
        }
        return Response(
            content=json.dumps(body, indent=2, default=str),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="conversation-{conversation_id}.json"'
            },
        )

    lines = [f"# {title}", ""]
    for m in rows:
        role = sender_to_role(m.sender)
        who = {"user": "You", "assistant": "Assistant", "system": "System"}.get(
            role, role.title()
        )
        ts = m.created_at.strftime("%Y-%m-%d %H:%M") if m.created_at else ""
        lines.append(f"### {who}  \n*{ts}*\n")
        lines.append(m.message or "")
        lines.append("")
    md = "\n".join(lines)
    return PlainTextResponse(
        content=md,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="conversation-{conversation_id}.md"'
        },
    )


# ───────────────────────── sharing ─────────────────────────────


def _share_url(token: str) -> str:
    return f"/share/{token}"


@router.post(
    "/{conversation_id}/share",
    response_model=ShareResult,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def enable_share(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> ShareResult:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    # Only the token digest is stored, so the raw link can be shown once, at
    # creation. Enabling sharing again therefore mints a fresh token (the
    # previous link stops working) instead of re-displaying the old one.
    # The link expires after the configured lifetime; enabling sharing
    # again is how the owner extends it, with a fresh link.
    raw_token = secrets.token_urlsafe(32)
    conv.share_token = hash_token(raw_token)
    conv.shared_at = datetime.now(timezone.utc)
    conv.share_expires_at = share_links.share_expires_at(conv.shared_at)
    await session.commit()
    await session.refresh(conv)
    _audit("share_enabled", ctx, resource_id=str(conversation_id))
    return ShareResult(
        share_token=raw_token,
        shared_at=conv.shared_at,
        share_expires_at=conv.share_expires_at,
        share_url=_share_url(raw_token),
        is_shared=True,
    )


@router.delete(
    "/{conversation_id}/share",
    response_model=ShareResult,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def disable_share(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> ShareResult:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    conv.share_token = None
    conv.shared_at = None
    conv.share_expires_at = None
    await session.commit()
    _audit("share_disabled", ctx, resource_id=str(conversation_id))
    return ShareResult(is_shared=False)


# ──────────────────── suggested questions ──────────────────────
