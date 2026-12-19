"""Outbound messaging for the send_message workflow step.

A channel can only send when a sender is registered for it (production
entry points register the real channel adapters via
:func:`ensure_default_senders`). Consent, suppression, quiet hours and
the daily attempt cap are checked before anything is dispatched.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.conversation import Conversation
from app.database.models.lead import Lead
from app.database.models.message import Message, MessageSender
from app.database.models.workflow import StepType, Workflow, WorkflowRunStep
from app.services import contact_policy_service
from app.services.outreach_policy import Consent, ContactState, check_outbound
from app.services.workflow.common import (
    StepFailed,
    StepSkipped,
    _render,
    _render_context,
    _type_value,
    _utcnow,
)
from app.services.workflow_senders import (
    SUPPORTED_CHANNELS,
    ChannelOutboundSender,
    OutboundNotConfigured,
)

log = logging.getLogger("app.workflow")

_PRIVATE_CHANNEL_FIELDS = {"whatsapp": "phone", "sms": "phone", "email": "email"}


# Instagram DMs are addressed by the lead's Instagram-scoped id, kept in lead.extra.
_INSTAGRAM_ID_KEY = "instagram_id"


_CONSENT_STATES: dict[str, Consent] = {
    "granted": "given",
    "given": "given",
    "denied": "withdrawn",
    "withdrawn": "withdrawn",
}


class OutboundSender(Protocol):
    """Delivers one outbound message on one channel. Raises on failure."""

    async def send(
        self,
        *,
        channel: str,
        recipient: str,
        text: str,
        organization_id: uuid.UUID,
        lead_id: uuid.UUID,
    ) -> dict[str, Any] | None: ...


_OUTBOUND_SENDERS: dict[str, OutboundSender] = {}


def register_outbound_sender(channel: str, sender: OutboundSender) -> None:
    """Connect a channel to the send_message step. No sender means no send."""
    _OUTBOUND_SENDERS[channel] = sender


def unregister_outbound_sender(channel: str) -> None:
    _OUTBOUND_SENDERS.pop(channel, None)


def get_outbound_sender(channel: str) -> Optional[OutboundSender]:
    return _OUTBOUND_SENDERS.get(channel)


def ensure_default_senders() -> None:
    """Connect each supported channel to the real channel-adapter sender.

    Called by the production entry points. An explicitly registered sender for a
    channel is kept as it is, so tests and callers can still substitute one.
    """
    sender = ChannelOutboundSender()
    for channel in SUPPORTED_CHANNELS:
        _OUTBOUND_SENDERS.setdefault(channel, sender)


def _policy_consent(raw: Any) -> Consent:
    return _CONSENT_STATES.get(str(raw or "").lower(), "unknown")


async def _last_inbound_at(session: AsyncSession, lead: Lead) -> Optional[datetime]:
    if lead.conversation_id is None:
        return None
    value = await session.scalar(
        select(func.max(Message.created_at))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.id == lead.conversation_id,
            Conversation.organization_id == lead.organization_id,
            Message.sender == MessageSender.customer,
        )
    )
    if value is not None and value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


async def _attempts_last_24h(
    session: AsyncSession, organization_id: uuid.UUID, lead_id: uuid.UUID
) -> int:
    since = _utcnow() - timedelta(hours=24)
    count = await session.scalar(
        select(func.count(WorkflowRunStep.id)).where(
            WorkflowRunStep.organization_id == organization_id,
            WorkflowRunStep.type == StepType.notification,
            WorkflowRunStep.output["lead_id"].astext == str(lead_id),
            WorkflowRunStep.output["dispatched"].astext == "true",
            WorkflowRunStep.finished_at >= since,
        )
    )
    return int(count or 0)


async def _outbound_channel(
    session: AsyncSession, cfg: dict[str, Any], lead: Lead
) -> str:
    explicit = str(cfg.get("channel") or "").strip().lower()
    if explicit:
        return explicit
    if lead.conversation_id is not None:
        value = await session.scalar(
            select(Conversation.channel).where(
                Conversation.id == lead.conversation_id,
                Conversation.organization_id == lead.organization_id,
            )
        )
        if value is not None:
            return _type_value(value)
    return str(lead.source or "").lower()


def _recipient_for(channel: str, lead: Lead) -> str:
    if channel == "instagram":
        value = (lead.extra or {}).get(_INSTAGRAM_ID_KEY)
        if not value:
            raise StepFailed(
                "The lead has no Instagram account id for instagram messages."
            )
        return str(value)
    field_name = _PRIVATE_CHANNEL_FIELDS.get(channel)
    if field_name is None:
        raise StepFailed(
            f"Messages cannot be sent on the {channel} channel. "
            "Set the step channel to whatsapp, sms, instagram or email."
        )
    value = getattr(lead, field_name)
    if not value:
        noun = "email address" if field_name == "email" else "phone number"
        raise StepFailed(f"The lead has no {noun} for {channel}.")
    return str(value)


async def _consent_decision(
    session: AsyncSession, cfg: dict[str, Any], lead: Lead, channel: str
):
    extra = lead.extra or {}
    tz_name = extra.get("timezone")
    on_do_not_contact = await contact_policy_service.is_lead_suppressed(
        session, lead=lead, channel=channel
    )
    state = ContactState(
        consent=_policy_consent(extra.get("consent")),
        suppressed=on_do_not_contact or bool(extra.get("suppressed")),
        opted_out=bool(extra.get("opted_out")),
        timezone=tz_name if isinstance(tz_name, str) and tz_name else None,
        last_inbound_at=await _last_inbound_at(session, lead),
        attempts_last_24h=await _attempts_last_24h(
            session, lead.organization_id, lead.id
        ),
    )
    return check_outbound(
        contact=state,
        channel=channel,  # type: ignore[arg-type]
        now=_utcnow(),
        org_timezone=str(cfg.get("org_timezone") or "UTC"),
    )


async def _step_send_message(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
    lead: Optional[Lead],
) -> dict[str, Any]:
    if lead is None:
        raise StepFailed("This step needs a lead, and this run has no lead attached.")
    channel = await _outbound_channel(session, cfg, lead)
    recipient = _recipient_for(channel, lead)
    text = _render(str(cfg.get("message", "")), _render_context(context, lead)).strip()
    if not text:
        raise StepFailed("The send_message step has no message text.")

    base: dict[str, Any] = {
        "lead_id": str(lead.id),
        "channel": channel,
        "dispatched": False,
    }
    decision = await _consent_decision(session, cfg, lead, channel)
    if not decision.allowed:
        raise StepSkipped("Not sent. " + " ".join(decision.reasons), base)

    sender = get_outbound_sender(channel)
    if sender is None:
        raise StepFailed(
            f"No outbound adapter is configured for {channel}, so the message was not sent.",
            base,
        )
    base["dispatched"] = True
    try:
        details = await sender.send(
            channel=channel,
            recipient=recipient,
            text=text,
            organization_id=workflow.organization_id,
            lead_id=lead.id,
        )
    except OutboundNotConfigured as exc:
        # Nothing left the server, so this attempt does not count toward the daily cap.
        raise StepFailed(str(exc), {**base, "dispatched": False}) from exc
    except Exception as exc:  # noqa: BLE001 - provider detail is not shown to users
        log.warning(
            "outbound %s send failed for lead %s: %s",
            channel,
            lead.id,
            type(exc).__name__,
        )
        raise StepFailed(
            f"The {channel} provider did not accept the message.", base
        ) from exc
    # Senders may return which provider and binding carried the message.
    extra = details if isinstance(details, dict) else {}
    return {
        **base,
        **extra,
        "sent": True,
        "text": text[:500],
        "reason": f"Sent a {channel} message to the lead.",
    }
