"""Omnichannel message pipeline (Phase M) — one AI across every channel.

This is the single inbound→answer→memory path shared by **all** text/messaging
surfaces (WhatsApp, SMS, Email, Messenger, Instagram, Telegram, Slack, Teams,
Mobile/Desktop SDK). It deliberately reuses the exact same building blocks the
website chat already uses — :func:`answer_query` (RAG) and
:mod:`app.services.visitor_service` (cross-channel identity + shared memory) —
so there is never a second "AI" to maintain.

The unification promise ("a customer starts on the website, continues on
WhatsApp, calls support, replies to email — everything stays one conversation")
is delivered by the :class:`VisitorProfile`: every channel resolves the SAME
profile (by phone / email / handle) and contributes to one rolling memory, so
the agent always knows who it is talking to regardless of surface.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models.agent import Agent, AgentStatus
from app.database.models.channel_inbound_receipt import ChannelInboundReceipt
from app.database.models.conversation import (
    Conversation,
    ConversationChannel,
    ConversationStatus,
)
from app.database.models.message import Message, MessageSender
from app.services import (
    assistant_profiles,
    contact_policy_service,
    lead_service,
    visitor_service,
    workflow_triggers,
)
from app.services import escalation_service
from app.services.project_scope import resolve_project_id
from app.core.model_catalogue import cost_metadata_from_result
from app.services.rag_answer import answer_query, answer_query_stream
from app.services.voice.style import VoiceStyleConfig, shape_spoken_reply

log = logging.getLogger("app.omnichannel")

# Reuse (rather than start a new) conversation thread for the same person on
# the same channel when the last activity is within this window.
_THREAD_WINDOW = timedelta(hours=24)

_AGENT_UNAVAILABLE = (
    "Thanks for your message! Our assistant is briefly unavailable — "
    "we'll get back to you shortly."
)


@dataclass
class InboundMessage:
    """A provider-agnostic inbound message, produced by a channel adapter."""

    channel: str  # "whatsapp", "sms", "telegram", …
    organization_id: uuid.UUID
    agent_id: uuid.UUID
    text: str
    project_id: Optional[uuid.UUID] = None
    # Sender identity — whichever the channel knows.
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    handle: Optional[str] = None  # @username, page-scoped id, …
    external_id: Optional[str] = None  # provider's stable user id
    external_thread_id: Optional[str] = None  # provider conversation id
    # Provider's namespaced message id (e.g. "telegram:123"); redeliveries are dropped.
    provider_message_id: Optional[str] = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class OutboundReply:
    """The agent's reply, ready for the adapter to deliver back to the user."""

    text: str
    conversation_id: Optional[uuid.UUID] = None
    grounded: bool = False
    confidence: float = 0.0
    # False when the reply is a fallback. Recorded on the message metadata only; the text is sent as-is.
    generated: bool = False
    # Knowledge citations behind the reply (empty when none were retrieved).
    sources: list[dict[str, Any]] = field(default_factory=list)
    handled: bool = True
    # True when the message was a STOP-style opt-out: no AI reply is sent.
    opted_out: bool = False


def _channel_enum(channel: str) -> ConversationChannel:
    try:
        return ConversationChannel(channel)
    except ValueError:
        return ConversationChannel.chat


def _visitor_key(msg: InboundMessage) -> str:
    """Pick the most *unifying* resolution key so this person collapses onto
    the same profile they use elsewhere (phone ties to WhatsApp/SMS; email to chat)."""
    phone = visitor_service.normalize_phone(msg.phone)
    if phone:
        return phone
    email = visitor_service.normalize_email(msg.email)
    if email:
        return email
    if msg.external_id:
        return f"{msg.channel}:{msg.external_id}"
    if msg.handle:
        return f"{msg.channel}:{msg.handle}"
    return f"{msg.channel}:{uuid.uuid4().hex[:16]}"


async def _find_or_create_thread(
    session: AsyncSession,
    msg: InboundMessage,
    profile,
    channel_enum: ConversationChannel,
) -> Conversation:
    """Continue the visitor's recent thread on this channel, or open a new one."""
    conversation: Optional[Conversation] = None
    if profile is not None:
        conversation = await session.scalar(
            select(Conversation)
            .where(Conversation.organization_id == msg.organization_id)
            .where(Conversation.agent_id == msg.agent_id)
            .where(Conversation.channel == channel_enum)
            .where(Conversation.visitor_profile_id == profile.id)
            .where(Conversation.status == ConversationStatus.active)
            .where(Conversation.deleted_at.is_(None))
            .order_by(Conversation.last_message_at.desc().nullslast())
            .limit(1)
        )
        if conversation is not None and conversation.last_message_at is not None:
            if (
                visitor_service.now_utc() - conversation.last_message_at
                > _THREAD_WINDOW
            ):
                conversation = None  # too stale — start fresh

    if conversation is None:
        conversation = Conversation(
            organization_id=msg.organization_id,
            project_id=msg.project_id,
            agent_id=msg.agent_id,
            channel=channel_enum,
            status=ConversationStatus.active,
            title=(msg.text[:60] or f"{msg.channel} chat"),
            started_at=visitor_service.now_utc(),
            customer_name=msg.name,
            customer_email=visitor_service.normalize_email(msg.email),
            customer_phone=visitor_service.normalize_phone(msg.phone),
            extra={
                "source": msg.channel,
                "external_thread_id": msg.external_thread_id,
                "handle": msg.handle,
            },
        )
        session.add(conversation)
        await session.flush()
    return conversation


async def _claim_provider_message(session: AsyncSession, msg: InboundMessage) -> bool:
    """Record the provider's message id for this agent. False means it was already seen.

    The unique insert runs in a savepoint, so a duplicate rolls back only this insert.
    A first delivery that later fails keeps no receipt (the outer transaction rolls back),
    so the provider's retry is still processed.
    """
    if not msg.provider_message_id:
        return True
    try:
        async with session.begin_nested():
            session.add(
                ChannelInboundReceipt(
                    organization_id=msg.organization_id,
                    agent_id=msg.agent_id,
                    message_key=msg.provider_message_id[:255],
                )
            )
            await session.flush()
    except IntegrityError:
        return False
    return True


async def handle_inbound(session: AsyncSession, msg: InboundMessage) -> OutboundReply:
    """Resolve identity → thread → answer (RAG) → persist → share memory.

    Returns the reply text for the adapter to send back. Memory/identity flows
    through the SAME :class:`VisitorProfile` the website chat and messaging channels use, so
    the agent carries context across every channel.
    """
    text = (msg.text or "").strip()
    if not text:
        return OutboundReply(text="", handled=False)

    # A redelivered provider webhook gets no second turn and no second reply.
    if not await _claim_provider_message(session, msg):
        log.info("duplicate inbound ignored channel=%s", msg.channel)
        return OutboundReply(text="", handled=False)

    # Agent must be active — a paused agent never invokes the model. The agent's
    # config supplies the owner's persona, the persona profile and the contact hint.
    agent_row = await session.scalar(
        select(Agent)
        .options(selectinload(Agent.config))
        .where(Agent.id == msg.agent_id)
    )
    if isinstance(agent_row, Agent) and agent_row.status != AgentStatus.active:
        return OutboundReply(text=_AGENT_UNAVAILABLE, handled=True)
    agent_cfg = agent_row.config if isinstance(agent_row, Agent) else None
    cfg_extras = agent_cfg.config if agent_cfg is not None else None

    channel_enum = _channel_enum(msg.channel)

    project_id = await resolve_project_id(session, msg.organization_id, msg.project_id)

    # 1) Cross-channel identity + shared memory (Phase C).
    profile = await visitor_service.upsert_profile(
        session,
        organization_id=msg.organization_id,
        project_id=project_id,
        visitor_key=_visitor_key(msg),
        channel=msg.channel,
        name=msg.name,
        email=msg.email,
        phone=msg.phone,
        context={k: v for k, v in (msg.meta or {}).items() if v is not None},
        # Provider channels assert the sender identity (WhatsApp/SMS number).
        identity_verified=True,
    )

    # 2) Thread into one conversation per visitor per channel.
    conversation = await _find_or_create_thread(session, msg, profile, channel_enum)
    visitor_service.link_conversation(profile, conversation, channel=msg.channel)
    digest = visitor_service.build_memory_digest(profile, current_channel=msg.channel)

    # 3) Persist the customer's message, then let workflows see it.
    customer_message = Message(
        conversation_id=conversation.id,
        sender=MessageSender.customer,
        message=text,
    )
    session.add(customer_message)
    await session.flush()

    # 3b) STOP-style reply on any channel: record the opt-out and send no AI reply.
    # Runs before workflows so no automation answers the contact after they opted out.
    if contact_policy_service.is_opt_out_message(text):
        added = await contact_policy_service.record_opt_out(
            session,
            organization_id=msg.organization_id,
            values=[msg.phone, msg.email],
            reason=f"STOP reply on {msg.channel}",
        )
        if not (msg.phone or msg.email):
            log.warning("opt-out on %s with no phone or email to record", msg.channel)
        log.info("opt_out_recorded channel=%s entries_added=%s", msg.channel, added)
        conversation.last_message_at = visitor_service.now_utc()
        return OutboundReply(
            text="",
            conversation_id=conversation.id,
            handled=False,
            opted_out=True,
        )

    await workflow_triggers.fire_message_received(
        session,
        organization_id=msg.organization_id,
        project_id=msg.project_id,
        conversation_id=conversation.id,
        message_id=customer_message.id,
    )

    # 4) Generate via the SAME RAG answer pipeline the website chat uses.
    result = await answer_query(
        session,
        text,
        msg.organization_id,
        project_id=project_id,
        top_k=5,
        extra_context=digest,
        persona=agent_cfg.system_prompt if agent_cfg is not None else None,
        assistant_profile=assistant_profiles.resolve_profile(cfg_extras, msg.channel),
        business_contact=assistant_profiles.contact_hint(cfg_extras),
    )
    answer = result.get("answer", "")
    if msg.channel == "voice":
        # Spoken replies are short and citation-free (see voice.style);
        # shaping before persistence keeps transcript and speech identical.
        answer = shape_spoken_reply(answer) or answer
    handoff = bool(result.get("handoff"))
    if handoff:
        # Promise follow-up only when the visitor left a way to be reached.
        answer = escalation_service.handoff_reply(
            answer,
            contact_known=escalation_service.has_contact(msg.email, msg.phone),
        )

    # 5) Persist the agent's reply + roll memory forward.
    session.add(
        Message(
            conversation_id=conversation.id,
            sender=MessageSender.agent,
            message=answer,
            token_count=int(result.get("total_tokens") or 0) or None,
            metadata_={
                "grounded": result.get("grounded"),
                "confidence": result.get("confidence"),
                "model": result.get("model"),
                "channel": msg.channel,
                "generated": bool(result.get("generated", False)),
                "handoff": handoff,
                "prompt_tokens": int(result.get("prompt_tokens") or 0),
                "completion_tokens": int(result.get("completion_tokens") or 0),
                "total_tokens": int(result.get("total_tokens") or 0),
                # Recorded generation latency (0 = no model call). The admin
                # voice-latency view reads this; it is never estimated later.
                "latency_ms": int(result.get("latency_ms") or 0),
                **cost_metadata_from_result(result),
                # Persisted so the inbox shows the citations behind the reply.
                "sources": result.get("sources") or [],
            },
        )
    )
    if handoff:
        # No supporting passage: the question goes to the team as a lead note.
        await lead_service.upsert_conversation_lead(
            session,
            organization_id=msg.organization_id,
            project_id=msg.project_id,
            conversation_id=conversation.id,
            agent_id=msg.agent_id,
            name=msg.name,
            email=msg.email,
            phone=msg.phone,
            intent=text[:255],
            message=text,
            source=msg.channel,
        )
        await escalation_service.create_escalation(
            session,
            organization_id=msg.organization_id,
            project_id=project_id,
            channel=msg.channel,
            question=text,
            conversation_id=conversation.id,
            name=msg.name,
            email=msg.email,
            phone=msg.phone,
        )
    conversation.last_message_at = visitor_service.now_utc()
    visitor_service.append_memory(profile, channel=msg.channel, role="user", text=text)
    visitor_service.append_memory(
        profile, channel=msg.channel, role="assistant", text=answer
    )

    return OutboundReply(
        text=answer,
        conversation_id=conversation.id,
        grounded=bool(result.get("grounded")),
        confidence=float(result.get("confidence") or 0.0),
        generated=bool(result.get("generated", False)),
        sources=result.get("sources") or [],
        handled=True,
    )


@dataclass
class StreamedTurnEvent:
    """One event from :func:`handle_inbound_stream`.

    ``sentence`` events are speakable reply text in order; the single
    ``final`` event carries the completed :class:`OutboundReply`.
    ``conversation_id`` is set as soon as the thread is known so a caller
    interrupted mid-reply can record the partial turn against it.
    """

    kind: str  # "sentence" | "final"
    text: str = ""
    reply: Optional[OutboundReply] = None
    conversation_id: Optional[uuid.UUID] = None


async def handle_inbound_stream(
    session: AsyncSession,
    msg: InboundMessage,
    *,
    on_first_token: Any = None,
    latency: Any = None,
):
    """Streaming twin of :func:`handle_inbound` for spoken turns.

    Identical identity, thread, opt-out, workflow and memory behaviour, but
    the reply is yielded sentence by sentence (see
    :func:`app.services.rag_answer.answer_query_stream`) so speech can start
    before generation finishes. Unlike :func:`handle_inbound`, this owns its
    commits: the caller's message is committed before generation starts (a
    barge-in must not roll it back) and the agent reply is committed when
    the stream completes. If the caller cancels mid-reply (barge-in), the
    partial spoken text is the caller's to record with
    :func:`record_partial_reply`; the AI budget reservation for an
    interrupted turn is left unsettled, which over-counts conservatively
    rather than under-counting spend.
    """
    text = (msg.text or "").strip()
    if not text:
        yield StreamedTurnEvent("final", reply=OutboundReply(text="", handled=False))
        return
    if not await _claim_provider_message(session, msg):
        log.info("duplicate inbound ignored channel=%s", msg.channel)
        yield StreamedTurnEvent("final", reply=OutboundReply(text="", handled=False))
        return

    agent_row = await session.scalar(
        select(Agent)
        .options(selectinload(Agent.config))
        .where(Agent.id == msg.agent_id)
    )
    if isinstance(agent_row, Agent) and agent_row.status != AgentStatus.active:
        yield StreamedTurnEvent("sentence", _AGENT_UNAVAILABLE)
        yield StreamedTurnEvent(
            "final",
            reply=OutboundReply(text=_AGENT_UNAVAILABLE, handled=True),
        )
        return
    agent_cfg = agent_row.config if isinstance(agent_row, Agent) else None
    cfg_extras = agent_cfg.config if agent_cfg is not None else None
    channel_enum = _channel_enum(msg.channel)
    project_id = await resolve_project_id(session, msg.organization_id, msg.project_id)
    profile = await visitor_service.upsert_profile(
        session,
        organization_id=msg.organization_id,
        project_id=project_id,
        visitor_key=_visitor_key(msg),
        channel=msg.channel,
        name=msg.name,
        email=msg.email,
        phone=msg.phone,
        context={k: v for k, v in (msg.meta or {}).items() if v is not None},
        identity_verified=True,
    )
    conversation = await _find_or_create_thread(session, msg, profile, channel_enum)
    visitor_service.link_conversation(profile, conversation, channel=msg.channel)
    digest = visitor_service.build_memory_digest(profile, current_channel=msg.channel)
    customer_message = Message(
        conversation_id=conversation.id,
        sender=MessageSender.customer,
        message=text,
    )
    session.add(customer_message)
    await session.flush()

    if contact_policy_service.is_opt_out_message(text):
        added = await contact_policy_service.record_opt_out(
            session,
            organization_id=msg.organization_id,
            values=[msg.phone, msg.email],
            reason=f"STOP reply on {msg.channel}",
        )
        if not (msg.phone or msg.email):
            log.warning("opt-out on %s with no phone or email to record", msg.channel)
        log.info("opt_out_recorded channel=%s entries_added=%s", msg.channel, added)
        conversation.last_message_at = visitor_service.now_utc()
        await session.commit()
        yield StreamedTurnEvent(
            "final",
            reply=OutboundReply(
                text="",
                conversation_id=conversation.id,
                handled=False,
                opted_out=True,
            ),
            conversation_id=conversation.id,
        )
        return

    await workflow_triggers.fire_message_received(
        session,
        organization_id=msg.organization_id,
        project_id=msg.project_id,
        conversation_id=conversation.id,
        message_id=customer_message.id,
    )
    # Commit the caller's turn before generation: a barge-in cancels the
    # reply, never the record of what the caller said.
    await session.commit()

    result: dict[str, Any] = {}
    async for event in answer_query_stream(
        session,
        text,
        msg.organization_id,
        project_id=project_id,
        top_k=5,
        extra_context=digest,
        persona=agent_cfg.system_prompt if agent_cfg is not None else None,
        assistant_profile=assistant_profiles.resolve_profile(cfg_extras, msg.channel),
        business_contact=assistant_profiles.contact_hint(cfg_extras),
        on_first_token=on_first_token,
    ):
        if event.kind == "sentence" and event.text:
            # Style shaping on the streamed path too: strip citations /
            # markdown / symbols per sentence; backchannel stays off here
            # so a filler is never repeated on every sentence.
            shaped = shape_spoken_reply(
                event.text,
                replace(VoiceStyleConfig.from_env(), backchannel_enabled=False),
            )
            yield StreamedTurnEvent(
                "sentence", shaped or event.text, conversation_id=conversation.id
            )
        elif event.kind == "final" and event.result is not None:
            result = event.result

    answer = result.get("answer", "")
    handoff = bool(result.get("handoff"))
    if handoff:
        # The spoken handoff line was already emitted by the answer stream;
        # lead/escalation records mirror the non-streaming path.
        await lead_service.upsert_conversation_lead(
            session,
            organization_id=msg.organization_id,
            project_id=msg.project_id,
            conversation_id=conversation.id,
            agent_id=msg.agent_id,
            name=msg.name,
            email=msg.email,
            phone=msg.phone,
            intent=text[:255],
            message=text,
            source=msg.channel,
        )
        await escalation_service.create_escalation(
            session,
            organization_id=msg.organization_id,
            project_id=project_id,
            channel=msg.channel,
            question=text,
            conversation_id=conversation.id,
            name=msg.name,
            email=msg.email,
            phone=msg.phone,
        )
    metadata: dict[str, Any] = {
        "grounded": result.get("grounded"),
        "confidence": result.get("confidence"),
        "model": result.get("model"),
        "channel": msg.channel,
        "generated": bool(result.get("generated", False)),
        "handoff": handoff,
        "streamed": True,
        "latency_ms": int(result.get("latency_ms") or 0),
        "sources": result.get("sources") or [],
        **cost_metadata_from_result(result),
    }
    if latency is not None:
        metadata["voice_latency"] = latency.summary()
    session.add(
        Message(
            conversation_id=conversation.id,
            sender=MessageSender.agent,
            message=answer,
            metadata_=metadata,
        )
    )
    conversation.last_message_at = visitor_service.now_utc()
    visitor_service.append_memory(profile, channel=msg.channel, role="user", text=text)
    visitor_service.append_memory(
        profile, channel=msg.channel, role="assistant", text=answer
    )
    await session.commit()
    yield StreamedTurnEvent(
        "final",
        reply=OutboundReply(
            text=answer,
            conversation_id=conversation.id,
            grounded=bool(result.get("grounded")),
            confidence=float(result.get("confidence") or 0.0),
            generated=bool(result.get("generated", False)),
            sources=result.get("sources") or [],
            handled=True,
        ),
        conversation_id=conversation.id,
    )


async def record_partial_reply(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    text: str,
    channel: str = "voice",
) -> None:
    """Persist the part of a reply the caller heard before barging in."""
    spoken = (text or "").strip()
    if not spoken:
        return
    session.add(
        Message(
            conversation_id=conversation_id,
            sender=MessageSender.agent,
            message=spoken,
            metadata_={"channel": channel, "streamed": True, "interrupted": True},
        )
    )
    await session.commit()
