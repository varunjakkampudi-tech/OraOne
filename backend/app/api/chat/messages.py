"""Suggested questions, regeneration, message send and streaming endpoints."""

from __future__ import annotations
import json
import uuid
from datetime import datetime, timezone
from typing import AsyncIterator
from fastapi import Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.message import Message, MessageSender
from app.database.session import get_db
from app.middleware.org_context import OrgContext, get_current_organization
from app.core.permissions import Permission
from app.middleware.org_context import require_permission
from app.providers import AIProviderError, estimate_tokens
from app.core.model_catalogue import cost_metadata
from app.providers.base import ChatMessage
from app.schemas.chat import (
    ChatMessageOut,
    MessageSend,
    SendMessageResult,
    SuggestedQuestions,
)
from app.services.agent_runtime import AgentRuntime
from app.services import grounding, rag_service
from fastapi import APIRouter
from app.api.chat.helpers import _audit, _load_thread, _msg_out, log

router = APIRouter(prefix="/api/conversations", tags=["chat"])

_FALLBACK_QUESTIONS = [
    "Can you summarize the key points so far?",
    "What should I do next?",
    "Can you explain that in more detail?",
]


@router.get("/{conversation_id}/suggested-questions", response_model=SuggestedQuestions)
async def suggested_questions(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SuggestedQuestions:
    """Propose follow-up questions based on the last assistant turn.
    Falls back to deterministic prompts when the AI provider is down."""
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")

    last_assistant = await session.scalar(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .where(Message.sender == MessageSender.agent)
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    if last_assistant is None:
        return SuggestedQuestions(questions=list(_FALLBACK_QUESTIONS))

    runtime = AgentRuntime(session, ctx)
    agent = await runtime.load_agent(conv.agent_id)
    prompt = (
        "Based on the assistant's last message below, propose exactly three short, "
        "distinct follow-up questions a user might ask next. Return one per line, no numbering.\n\n"
        f"Assistant: {last_assistant.message[:1500]}"
    )
    try:
        if agent is None:
            raise RuntimeError("agent unavailable")
        ai = await runtime.generate_reply(
            agent, [ChatMessage(role="user", content=prompt)]
        )
        qs = [
            line.strip(" -•\t")
            for line in (ai.content or "").splitlines()
            if line.strip(" -•\t")
        ][:3]
        if not qs:
            raise RuntimeError("empty completion")
    except Exception as e:  # noqa: BLE001 — graceful degradation
        log.info("suggested_questions fallback: %s", e)
        qs = list(_FALLBACK_QUESTIONS)
    return SuggestedQuestions(questions=qs)


# ─────────────────────────── regenerate ────────────────────────


@router.post(
    "/{conversation_id}/regenerate",
    response_model=SendMessageResult,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def regenerate_last(
    conversation_id: uuid.UUID,
    use_knowledge: bool = Query(default=True),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SendMessageResult:
    """Re-run the model on the most recent user turn, replacing the last
    assistant reply."""
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")

    last_user = await session.scalar(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .where(Message.sender == MessageSender.customer)
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    if last_user is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing to regenerate yet.")

    runtime = AgentRuntime(session, ctx)
    agent = await runtime.load_agent(conv.agent_id)
    if agent is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The agent for this conversation is unavailable."
        )

    # Drop the trailing assistant message(s) that followed the last user turn.
    later_assistants = list(
        (
            await session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .where(Message.sender == MessageSender.agent)
                .where(Message.created_at >= last_user.created_at)
            )
        ).all()
    )
    for m in later_assistants:
        await session.delete(m)
    await session.flush()

    messages, retrieved = await runtime.build_payload(
        agent,
        conversation_id,
        last_user.message,
        history_limit=20,
        use_knowledge=use_knowledge,
    )
    sources = rag_service.dedupe_sources(retrieved)
    try:
        ai = await runtime.generate_reply(
            agent,
            messages,
            passages=[c.content for c in retrieved],
        )
    except AIProviderError as e:
        raise _provider_http_error(e) from e

    assistant_msg = Message(
        conversation_id=conversation_id,
        sender=MessageSender.agent,
        message=ai.content,
        token_count=ai.usage.total_tokens,
        metadata_={
            "model": ai.model,
            "provider": runtime.provider.name,
            "regenerated": True,
            "usage": ai.usage.as_dict(),
            **cost_metadata(
                ai.model,
                getattr(ai.usage, "prompt_tokens", 0),
                getattr(ai.usage, "completion_tokens", 0),
            ),
            "context_chunks": len(retrieved),
            "sources": sources,
        },
    )
    session.add(assistant_msg)
    conv.last_message_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(assistant_msg)
    await session.refresh(last_user)
    _audit("regenerated", ctx, resource_id=str(conversation_id))
    return SendMessageResult(
        conversation_id=conversation_id,
        title=conv.title,
        user_message=_msg_out(last_user),
        assistant_message=_msg_out(assistant_msg),
        usage=ai.usage.as_dict(),
        context_used=len(retrieved),
        sources=sources,
        # A model reply was produced; provider failures raise instead of falling back.
        generated=True,
    )


# ───────────────────────── messages ────────────────────────────


@router.get("/{conversation_id}/messages", response_model=list[ChatMessageOut])
async def list_messages(
    conversation_id: uuid.UUID,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> list[ChatMessageOut]:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    q = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = list((await session.scalars(q)).all())
    return [_msg_out(m) for m in rows]


async def _persist_user_message(
    session: AsyncSession, conversation_id: uuid.UUID, content: str
) -> Message:
    msg = Message(
        conversation_id=conversation_id,
        sender=MessageSender.customer,
        message=content,
        token_count=estimate_tokens(content),
        metadata_={},
    )
    session.add(msg)
    await session.flush()
    return msg


def _provider_http_error(e: AIProviderError) -> HTTPException:
    """Map a normalised provider error to a graceful HTTP response."""
    mapping = {
        "timeout": status.HTTP_504_GATEWAY_TIMEOUT,
        "rate_limit": status.HTTP_429_TOO_MANY_REQUESTS,
        "auth": status.HTTP_502_BAD_GATEWAY,
        "context_overflow": status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        "network": status.HTTP_502_BAD_GATEWAY,
        "provider": status.HTTP_502_BAD_GATEWAY,
    }
    code = mapping.get(e.code, status.HTTP_502_BAD_GATEWAY)
    return HTTPException(code, detail={"error": e.code, "message": str(e)})


@router.post(
    "/{conversation_id}/messages",
    response_model=SendMessageResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: MessageSend,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> SendMessageResult:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")

    runtime = AgentRuntime(session, ctx)
    agent = await runtime.load_agent(conv.agent_id)
    if agent is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The agent for this conversation is unavailable."
        )

    # Build the model payload from history BEFORE persisting the new user
    # turn, so the current message isn't duplicated in the prompt.
    is_first = (
        await session.scalar(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation_id
            )
        )
    ) == 0

    messages, retrieved = await runtime.build_payload(
        agent,
        conversation_id,
        payload.content,
        history_limit=payload.history_limit,
        use_knowledge=payload.use_knowledge,
    )
    sources = rag_service.dedupe_sources(retrieved)

    _audit(
        "message_sent",
        ctx,
        resource_id=str(conversation_id),
        meta={"chars": len(payload.content)},
    )

    # AI quota/cost reservation happens inside runtime.generate_reply
    # (reserve/settle); do not record usage again here (double-count).

    try:
        ai = await runtime.generate_reply(
            agent,
            messages,
            passages=[c.content for c in retrieved],
        )
    except AIProviderError as e:
        log.warning("provider error code=%s: %s", e.code, e)
        raise _provider_http_error(e) from e

    # Persist user turn first (so its timestamp precedes the assistant's).
    user_msg = await _persist_user_message(session, conversation_id, payload.content)

    assistant_msg = Message(
        conversation_id=conversation_id,
        sender=MessageSender.agent,
        message=ai.content,
        token_count=ai.usage.total_tokens,
        metadata_={
            "model": ai.model,
            "provider": runtime.provider.name,
            "finish_reason": ai.finish_reason,
            "usage": ai.usage.as_dict(),
            **cost_metadata(
                ai.model,
                getattr(ai.usage, "prompt_tokens", 0),
                getattr(ai.usage, "completion_tokens", 0),
            ),
            "context_chunks": len(retrieved),
            "sources": sources,
        },
    )
    session.add(assistant_msg)
    await session.flush()

    # Thread bookkeeping: bump activity + auto-title on first turn.
    conv.last_message_at = datetime.now(timezone.utc)
    if is_first:
        conv.title = await runtime.generate_title(payload.content)
    await session.commit()
    await session.refresh(user_msg)
    await session.refresh(assistant_msg)
    await session.refresh(conv)

    _audit(
        "response_generated",
        ctx,
        resource_id=str(conversation_id),
        meta={"usage": ai.usage.as_dict(), "model": ai.model},
    )

    return SendMessageResult(
        conversation_id=conversation_id,
        title=conv.title,
        user_message=_msg_out(user_msg),
        assistant_message=_msg_out(assistant_msg),
        usage=ai.usage.as_dict(),
        context_used=len(retrieved),
        sources=sources,
        # A model reply was produced; provider failures raise instead of falling back.
        generated=True,
    )


# ───────────────────────── streaming (SSE) ─────────────────────


def _text_chunks(text: str, size: int) -> list[str]:
    """Split text into fixed-size pieces for the stream, without splitting words."""
    out: list[str] = []
    buf = ""
    for word in text.split(" "):
        candidate = f"{buf} {word}" if buf else word
        if len(candidate) > size and buf:
            out.append(buf + " ")
            buf = word
        else:
            buf = candidate
    if buf:
        out.append(buf)
    return out


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post(
    "/{conversation_id}/stream",
    dependencies=[Depends(require_permission(Permission.CHAT_USE))],
)
async def stream_message(
    conversation_id: uuid.UUID,
    payload: MessageSend,
    ctx: OrgContext = Depends(get_current_organization),
    session: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    conv = await _load_thread(session, ctx, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")

    runtime = AgentRuntime(session, ctx)
    agent = await runtime.load_agent(conv.agent_id)
    if agent is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The agent for this conversation is unavailable."
        )

    is_first = (
        await session.scalar(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation_id
            )
        )
    ) == 0

    messages, retrieved = await runtime.build_payload(
        agent,
        conversation_id,
        payload.content,
        history_limit=payload.history_limit,
        use_knowledge=payload.use_knowledge,
    )
    sources = rag_service.dedupe_sources(retrieved)

    async def event_stream() -> AsyncIterator[str]:
        _audit("streaming_started", ctx, resource_id=str(conversation_id))
        yield _sse("start", {"conversation_id": str(conversation_id)})

        # Persist the user turn up-front so it survives a mid-stream
        # disconnect (reconnect-safe).
        user_msg = await _persist_user_message(
            session, conversation_id, payload.content
        )
        await session.commit()
        yield _sse("user_saved", {"id": str(user_msg.id)})

        acc: list[str] = []
        try:
            # Collect the whole reply first. Nothing reaches the visitor until the
            # grounding rule has run on the complete text, so an unsupported claim
            # cannot be streamed out and then corrected.
            async for piece in runtime.stream_reply(agent, messages):
                acc.append(piece)
            final, _changed = grounding.enforce_grounded(
                "".join(acc), [c.content for c in retrieved]
            )
            acc = [final] if final else []
            for chunk in _text_chunks(final, 60):
                yield _sse("token", {"delta": chunk})
        except AIProviderError as e:
            log.warning("stream provider error code=%s: %s", e.code, e)
            yield _sse("error", {"error": e.code, "message": str(e)})
        except Exception:  # noqa: BLE001 — never crash the stream
            log.exception("unexpected stream failure")
            yield _sse("error", {"error": "unknown", "message": "Streaming failed."})
        finally:
            content = "".join(acc)
            if content:
                prompt_tokens = sum(estimate_tokens(m.content) for m in messages)
                completion_tokens = estimate_tokens(content)
                total = prompt_tokens + completion_tokens
                assistant_msg = Message(
                    conversation_id=conversation_id,
                    sender=MessageSender.agent,
                    message=content,
                    token_count=total,
                    metadata_={
                        "model": getattr(runtime, "last_stream_model", None)
                        or getattr(agent, "model", None),
                        "provider": runtime.provider.name,
                        "streamed": True,
                        # Streams report no usage block; the token counts
                        # below are estimates, and the cost says so.
                        **cost_metadata(
                            getattr(runtime, "last_stream_model", None)
                            or getattr(agent, "model", None),
                            prompt_tokens,
                            completion_tokens,
                            estimated=True,
                        ),
                        "usage": {
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "total_tokens": total,
                        },
                        "context_chunks": len(retrieved),
                        "sources": sources,
                    },
                )
                session.add(assistant_msg)
                conv.last_message_at = datetime.now(timezone.utc)
                if is_first:
                    conv.title = await runtime.generate_title(payload.content)
                await session.commit()
                await session.refresh(assistant_msg)
                _audit(
                    "streaming_completed",
                    ctx,
                    resource_id=str(conversation_id),
                    meta={"total_tokens": total},
                )
                yield _sse(
                    "done",
                    {
                        "message_id": str(assistant_msg.id),
                        "title": conv.title,
                        "content": content,
                        "usage": assistant_msg.metadata_["usage"],
                        "context_used": len(retrieved),
                        "sources": sources,
                        "generated": True,
                    },
                )
            else:
                yield _sse(
                    "done",
                    {
                        "content": "",
                        "usage": {},
                        "context_used": 0,
                        "sources": [],
                        "generated": False,
                    },
                )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # disable nginx buffering for live SSE
        },
    )
