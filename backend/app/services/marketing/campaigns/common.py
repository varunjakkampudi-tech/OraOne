"""Marketing campaigns: limits, validation, consent policy and attempt counting."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import (
    datetime,
    timedelta,
    timezone,
)
from typing import (
    Any,
    Optional,
    Sequence,
)
from sqlalchemy import (
    func,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.marketing import (
    MarketingChannel,
    MarketingRecipient,
    MarketingRecipientStatus,
)
from app.services import contact_policy_service
from app.services.outreach_policy import (
    ContactState,
    check_outbound,
)
from app.services.visitor_service import normalize_email


log = logging.getLogger("app.marketing.campaigns")

MAX_RECIPIENTS = 500
SEND_BATCH_SIZE = 25
# A recipient still "sending" this long after its claim was taken was interrupted.
SENDING_CLAIM_TIMEOUT = timedelta(minutes=15)
MAX_NAME_LENGTH = 120
MAX_SUBJECT_LENGTH = 200
MAX_BODY_LENGTH = 10_000
EMAIL_NO_PROVIDER_REASON = "No email delivery provider is connected yet"
UNSUBSCRIBE_UNAVAILABLE_REASON = (
    "The unsubscribe link cannot be built because PUBLIC_API_BASE_URL is not set on the server, "
    "so the email was not sent."
)
PROVIDER_REFUSED_REASON = "The provider did not accept the message."

_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CONSENT_STATES = {
    "granted": "given",
    "given": "given",
    "denied": "withdrawn",
    "withdrawn": "withdrawn",
}
_PLAIN_REASONS = {
    "It is outside calling hours for this contact (08:00 to 21:00 local).": (
        "It is outside messaging hours (08:00 to 21:00 in the contact's time zone)."
    ),
}


class CampaignError(ValueError):
    """Plain-language reason a request cannot be completed. Safe to show to users."""


class CampaignNotFound(CampaignError):
    pass


class CampaignConflict(CampaignError):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def validate_campaign_input(
    *,
    name: str,
    channel: str,
    subject: Optional[str],
    body: str,
    lead_ids: Sequence[uuid.UUID],
) -> None:
    if not name.strip():
        raise CampaignError("Give the campaign a name.")
    if len(name.strip()) > MAX_NAME_LENGTH:
        raise CampaignError(
            f"The campaign name must be {MAX_NAME_LENGTH} characters or fewer."
        )
    if channel not in MarketingChannel.ALL:
        raise CampaignError("Choose a channel: email, SMS or WhatsApp.")
    if channel == MarketingChannel.email and not (subject or "").strip():
        raise CampaignError("Email campaigns need a subject line.")
    if subject is not None and len(subject) > MAX_SUBJECT_LENGTH:
        raise CampaignError(
            f"The subject must be {MAX_SUBJECT_LENGTH} characters or fewer."
        )
    if not body.strip():
        raise CampaignError("Write the message before saving the campaign.")
    if len(body) > MAX_BODY_LENGTH:
        raise CampaignError(
            f"The message must be {MAX_BODY_LENGTH} characters or fewer."
        )
    if not lead_ids:
        raise CampaignError("Choose at least one lead.")
    if len(set(lead_ids)) > MAX_RECIPIENTS:
        raise CampaignError(f"A campaign can reach at most {MAX_RECIPIENTS} leads.")


def address_for(channel: str, lead: Any) -> tuple[Optional[str], Optional[str]]:
    """The address a message goes to, or a plain-language reason there is none."""
    if channel == MarketingChannel.email:
        email = normalize_email(lead.email) if lead.email else None
        if not email:
            return None, "This lead has no email address."
        if not _EMAIL_SHAPE.match(email):
            return None, "The email address does not look valid."
        return email, None
    raw = (lead.phone or "").strip()
    if not raw:
        return None, "This lead has no phone number."
    phone = contact_policy_service.normalise_value(raw)
    if not phone or not phone.startswith("+"):
        return None, "The phone number needs a + and a country code."
    return phone, None


def policy_reasons(
    *,
    lead: Any,
    channel: str,
    suppressed: bool,
    attempts_last_24h: int,
    now: datetime,
    org_timezone: str = "UTC",
) -> list[str]:
    """Every reason the policy refuses this lead right now. Empty when the message may go."""
    extra = lead.extra or {}
    tz_name = extra.get("timezone")
    state = ContactState(
        consent=_CONSENT_STATES.get(str(extra.get("consent") or "").lower(), "unknown"),  # type: ignore[arg-type]
        suppressed=suppressed or bool(extra.get("suppressed")),
        opted_out=bool(extra.get("opted_out")),
        timezone=tz_name if isinstance(tz_name, str) and tz_name else None,
        last_inbound_at=None,
        attempts_last_24h=attempts_last_24h,
    )
    decision = check_outbound(
        contact=state,
        channel=channel,  # type: ignore[arg-type]
        now=now,
        org_timezone=org_timezone,
        is_reply=False,
    )
    return [_PLAIN_REASONS.get(reason, reason) for reason in decision.reasons]


async def attempts_last_24h(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    lead_ids: Sequence[uuid.UUID],
    now: datetime,
) -> dict[uuid.UUID, int]:
    """Messages already sent to each lead in the rolling 24 hours (all channels count toward the cap)."""
    if not lead_ids:
        return {}
    rows = (
        await session.execute(
            select(MarketingRecipient.lead_id, func.count(MarketingRecipient.id))
            .where(MarketingRecipient.organization_id == organization_id)
            .where(MarketingRecipient.lead_id.in_(list(lead_ids)))
            .where(MarketingRecipient.status == MarketingRecipientStatus.sent)
            .where(MarketingRecipient.sent_at >= now - timedelta(hours=24))
            .group_by(MarketingRecipient.lead_id)
        )
    ).all()
    return {lead_id: int(count) for lead_id, count in rows}
