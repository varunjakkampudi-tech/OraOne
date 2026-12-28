"""Public API meta/agents/chat/conversations endpoints (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent, AgentStatus
from app.database.models.api_key import ApiKey
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.message import Message, MessageSender
from app.database.models.webhook import WebhookEventType
from app.database.session import get_db
from app.services import (
    webhook_outbox,
)
from app.services.rag_answer import answer_query
from app.core.model_catalogue import cost_metadata_from_result

from app.api.public_api.helpers import (
    ChatRequest,
    _iso,
    _now,
    _owns,
    _scoped,
    get_api_key_context,
    require_api_scope,
)

router = APIRouter(prefix="/api/v1", tags=["public-api"])


# ── meta ─────────────────────────────────────────────────────────────────────
@router.get("/ping")
async def ping(key: ApiKey = Depends(get_api_key_context)) -> dict:
    return {
        "ok": True,
        "organization_id": str(key.organization_id),
        "key_prefix": key.prefix,
        "scopes": key.scopes,
    }


# ── agents ───────────────────────────────────────────────────────────────────
@router.get("/agents")
async def list_agents_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("agents:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(Agent)
        .where(
            Agent.organization_id == key.organization_id,
            *_scoped(Agent, key),
            Agent.deleted_at.is_(None),
        )
        .order_by(Agent.created_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(a.id),
            "name": a.name,
            "description": a.description,
            "type": a.type.value if a.type else None,
            "status": a.status.value if a.status else None,
            "model": a.model,
            "created_at": _iso(a.created_at),
        }
        for a in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


# ── chat / RAG ───────────────────────────────────────────────────────────────
async def _resolve_agent(
    session: AsyncSession,
    organization_id: uuid.UUID,
    agent_id: Optional[uuid.UUID],
    *,
    project_id: Optional[uuid.UUID] = None,
) -> Optional[Agent]:
    if agent_id is not None:
        agent = await session.get(Agent, agent_id)
        if (
            agent
            and agent.organization_id == organization_id
            and agent.deleted_at is None
            and (project_id is None or agent.project_id == project_id)
        ):
            return agent
        return None
    row = await session.scalars(
        select(Agent)
        .where(
            Agent.organization_id == organization_id,
            Agent.deleted_at.is_(None),
            Agent.status == AgentStatus.active,
            *([Agent.project_id == project_id] if project_id is not None else []),
        )
        .order_by(Agent.created_at.asc())
        .limit(1)
    )
    return row.first()


def _estimate_tokens(*texts: str) -> int:
    return max(1, sum(len(t or "") for t in texts) // 4)


@router.post("/chat")
async def chat_v1(
    payload: ChatRequest,
    key: ApiKey = Depends(require_api_scope("chat:write")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    from app.services.project_scope import resolve_project_id

    project_id = await resolve_project_id(session, key.organization_id, key.project_id)
    result = await answer_query(
        session,
        payload.message,
        key.organization_id,
        project_id=project_id,
        knowledge_base_ids=payload.knowledge_base_ids,
        top_k=payload.top_k,
        model=payload.model,
        temperature=payload.temperature,
    )

    conversation_id: Optional[str] = None
    agent = await _resolve_agent(
        session, key.organization_id, payload.agent_id, project_id=key.project_id
    )
    if agent is not None:
        conversation: Optional[Conversation] = None
        is_new = False
        if payload.conversation_id is not None:
            conversation = await session.get(Conversation, payload.conversation_id)
            if conversation is not None and not _owns(conversation, key):
                conversation = None
        if conversation is None:
            conversation = Conversation(
                organization_id=key.organization_id,
                agent_id=agent.id,
                channel=ConversationChannel.chat,
                status=ConversationStatus.active,
                title=payload.message[:120],
                started_at=_now(),
                last_message_at=_now(),
                extra={"source": "api", "key_prefix": key.prefix},
            )
            session.add(conversation)
            await session.flush()
            is_new = True

        user_msg = Message(
            conversation_id=conversation.id,
            sender=MessageSender.customer,
            message=payload.message,
            token_count=_estimate_tokens(payload.message),
        )
        # Per-message observability — model, token split, indicative cost,
        # latency, and the citations the answer was grounded on.
        prompt_tokens = int(result.get("prompt_tokens") or 0)
        completion_tokens = int(result.get("completion_tokens") or 0)
        total_tokens = int(result.get("total_tokens") or 0) or (
            prompt_tokens + completion_tokens
        )
        used_model = result.get("model")
        cost_fields = cost_metadata_from_result(result)
        # Rollup adds only a stored figure; an unavailable cost adds
        # nothing and is labelled on the message instead of priced at 0.
        msg_cost = float(cost_fields.get("cost_usd") or 0.0)
        latency_ms = int(result.get("latency_ms") or 0)
        citations = result.get("sources", []) or []
        agent_msg = Message(
            conversation_id=conversation.id,
            sender=MessageSender.agent,
            message=result.get("answer", ""),
            token_count=total_tokens or _estimate_tokens(result.get("answer", "")),
            metadata_={
                "sources": citations,
                "citations": citations,
                "confidence": result.get("confidence"),
                "grounded": result.get("grounded"),
                "context_chunks": result.get("context_chunks"),
                "model": used_model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "generated": bool(result.get("generated", False)),
                **cost_fields,
                "latency_ms": latency_ms,
            },
        )
        session.add_all([user_msg, agent_msg])
        conversation.last_message_at = _now()
        # Roll observability up to the conversation so list views stay cheap.
        usage_roll = (
            dict(conversation.extra.get("usage", {}))
            if isinstance(conversation.extra, dict)
            else {}
        )
        models_seen = list(usage_roll.get("models", []))
        if used_model and used_model not in models_seen:
            models_seen.append(used_model)
        conv_extra = (
            dict(conversation.extra) if isinstance(conversation.extra, dict) else {}
        )
        conv_extra["usage"] = {
            "message_count": int(usage_roll.get("message_count", 0)) + 2,
            "total_tokens": int(usage_roll.get("total_tokens", 0))
            + (user_msg.token_count or 0)
            + total_tokens,
            "total_cost_usd": round(
                float(usage_roll.get("total_cost_usd", 0.0)) + msg_cost, 6
            ),
            "last_latency_ms": latency_ms,
            "models": models_seen,
            "last_model": used_model,
        }
        conversation.extra = conv_extra
        conversation_id = str(conversation.id)

        # Transactional outbox: enqueue in the SAME transaction as the
        # business data above, so "commit succeeded" and "webhook will be
        # delivered" are one atomic fact — no fire-and-forget task that a
        # process crash could silently lose (see app/services/webhook_outbox.py).
        if is_new:
            webhook_outbox.enqueue(
                session,
                organization_id=key.organization_id,
                event=WebhookEventType.CONVERSATION_CREATED,
                data={
                    "conversation_id": conversation_id,
                    "agent_id": str(agent.id),
                    "channel": "chat",
                },
            )
        webhook_outbox.enqueue(
            session,
            organization_id=key.organization_id,
            event=WebhookEventType.MESSAGE_CREATED,
            data={"conversation_id": conversation_id, "message": payload.message[:500]},
        )
        await session.commit()
        # Token/message usage is reserved+settled inside the agent runtime;
        # recording again here would double-count.

    response = {
        "object": "chat.completion",
        "conversation_id": conversation_id,
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "confidence": result.get("confidence", 0.0),
        "related_questions": result.get("related_questions", []),
        "grounded": result.get("grounded", False),
        "generated": result.get("generated", False),
        "model": result.get("model"),
        "usage": {
            "prompt_tokens": int(result.get("prompt_tokens") or 0),
            "completion_tokens": int(result.get("completion_tokens") or 0),
            "total_tokens": int(result.get("total_tokens") or 0),
            # None when the model reported no token split.
            "cost_usd": cost_metadata_from_result(result).get("cost_usd"),
            "cost_status": cost_metadata_from_result(result)["cost_status"],
            "latency_ms": int(result.get("latency_ms") or 0),
        },
    }
    return response


@router.get("/conversations")
async def list_conversations_v1(
    limit: int = Query(50, ge=1, le=200),
    key: ApiKey = Depends(require_api_scope("chat:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = await session.scalars(
        select(Conversation)
        .where(
            Conversation.organization_id == key.organization_id,
            *_scoped(Conversation, key),
            Conversation.deleted_at.is_(None),
        )
        .order_by(Conversation.started_at.desc())
        .limit(limit)
    )
    data = [
        {
            "id": str(c.id),
            "agent_id": str(c.agent_id) if c.agent_id else None,
            "channel": c.channel.value if c.channel else None,
            "status": c.status.value if c.status else None,
            "title": c.title,
            "started_at": _iso(c.started_at),
            "last_message_at": _iso(c.last_message_at),
        }
        for c in rows
    ]
    return {"object": "list", "count": len(data), "data": data}


@router.get("/conversations/{conversation_id}")
async def get_conversation_v1(
    conversation_id: uuid.UUID,
    key: ApiKey = Depends(require_api_scope("chat:read")),
    session: AsyncSession = Depends(get_db),
) -> dict:
    conv = await session.get(Conversation, conversation_id)
    if conv is None or not _owns(conv, key) or conv.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found."
        )
    msgs = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
    )
    return {
        "id": str(conv.id),
        "agent_id": str(conv.agent_id) if conv.agent_id else None,
        "channel": conv.channel.value if conv.channel else None,
        "status": conv.status.value if conv.status else None,
        "title": conv.title,
        "started_at": _iso(conv.started_at),
        "messages": [
            {
                "id": str(m.id),
                "sender": m.sender.value if m.sender else None,
                "message": m.message,
                "token_count": m.token_count,
                "created_at": _iso(m.created_at),
            }
            for m in msgs
        ],
    }
