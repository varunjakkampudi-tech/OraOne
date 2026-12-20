"""Marketing campaigns: claiming, sending batches and finishing campaigns."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import (
    Any,
    Optional,
)
from sqlalchemy import (
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.lead import Lead
from app.database.models.marketing import (
    MarketingCampaign,
    MarketingCampaignStatus,
    MarketingRecipient,
    MarketingRecipientStatus,
)
from app.services import contact_policy_service

from app.services.marketing.campaigns.common import (
    SEND_BATCH_SIZE,
    SENDING_CLAIM_TIMEOUT,
    CampaignConflict,
    _utcnow,
    address_for,
    policy_reasons,
    attempts_last_24h,
)
from app.services.marketing.campaigns.planning import get_campaign
from app.services.marketing.campaigns.delivery import _deliver


async def begin_send(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> MarketingCampaign:
    """Claim the campaign for sending. Only one caller can move it from draft or scheduled to sending."""
    campaign = await get_campaign(
        session,
        organization_id=organization_id,
        project_id=project_id,
        campaign_id=campaign_id,
    )
    if campaign.status not in MarketingCampaignStatus.EDITABLE:
        raise CampaignConflict(_already_done_message(campaign.status))
    claimed = (
        await session.execute(
            update(MarketingCampaign)
            .where(MarketingCampaign.id == campaign.id)
            .where(MarketingCampaign.organization_id == organization_id)
            .where(MarketingCampaign.status.in_(MarketingCampaignStatus.EDITABLE))
            .values(status=MarketingCampaignStatus.sending)
            .returning(MarketingCampaign.id)
        )
    ).all()
    if not claimed:
        raise CampaignConflict(
            "This campaign has already been sent or is being sent. No message was sent again."
        )
    campaign.status = MarketingCampaignStatus.sending
    return campaign


def _already_done_message(status: str) -> str:
    if status == MarketingCampaignStatus.cancelled:
        return "This campaign was cancelled, so it cannot be sent."
    if status == MarketingCampaignStatus.completed:
        return "This campaign has already been sent. No message was sent again."
    return "This campaign has already been sent or is being sent. No message was sent again."


async def _load_recipient_pair(
    session: AsyncSession, recipient_id: uuid.UUID, lead_id: uuid.UUID
):
    """Fresh copies of a recipient and its lead, read after a commit."""
    recipient = await session.get(MarketingRecipient, recipient_id)
    lead = await session.get(Lead, lead_id)
    return recipient, lead


async def send_next_batch(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    campaign_id: uuid.UUID,
    sender: Any,
    unsubscribe_base_url: str,
    batch_size: int = SEND_BATCH_SIZE,
    now: Optional[datetime] = None,
) -> int:
    """Process up to ``batch_size`` queued recipients. Returns how many were handled (0 means done).

    Three phases, so that no database lock is held during a provider call:

    1. Claim: apply the consent and policy checks, mark eligible recipients
       ``sending``, and commit (this releases the row locks).
    2. Send: call the provider for each claimed recipient, without a transaction open.
    3. Record: write each outcome and the campaign counters, then commit.

    A claim that is still ``sending`` long after it was taken means the worker stopped
    during phase 2. The provider may already have accepted that message, so the claim is
    marked failed for review and is never resent automatically.
    """
    current = now or _utcnow()
    campaign = await get_campaign(
        session,
        organization_id=organization_id,
        project_id=project_id,
        campaign_id=campaign_id,
    )

    # Stale claims from an interrupted worker: outcome unknown, so never auto-resend.
    stale = list(
        (
            await session.scalars(
                select(MarketingRecipient)
                .where(MarketingRecipient.organization_id == organization_id)
                .where(MarketingRecipient.campaign_id == campaign.id)
                .where(MarketingRecipient.status == MarketingRecipientStatus.sending)
                .where(MarketingRecipient.claimed_at < current - SENDING_CLAIM_TIMEOUT)
            )
        ).all()
    )
    for recipient in stale:
        recipient.status = MarketingRecipientStatus.failed
        recipient.failure_reason = (
            "The send outcome is unknown after a worker interruption. "
            "It was not resent automatically; check the provider before sending again."
        )
        campaign.failed_count += 1

    # Phase 1: claim.
    rows = (
        await session.execute(
            select(MarketingRecipient, Lead)
            .join(Lead, Lead.id == MarketingRecipient.lead_id)
            .where(MarketingRecipient.organization_id == organization_id)
            .where(MarketingRecipient.campaign_id == campaign.id)
            .where(MarketingRecipient.status == MarketingRecipientStatus.queued)
            .order_by(MarketingRecipient.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True, of=MarketingRecipient)
        )
    ).all()
    if not rows:
        await session.commit()
        return 0

    leads = [lead for _, lead in rows]
    suppressed = await contact_policy_service.suppressed_lead_ids(
        session, organization_id=organization_id, leads=leads, channel=campaign.channel
    )
    attempts = await attempts_last_24h(
        session,
        organization_id=organization_id,
        lead_ids=[lead.id for lead in leads],
        now=current,
    )

    to_send: list[tuple[uuid.UUID, uuid.UUID, str]] = []
    for recipient, lead in rows:
        reasons = policy_reasons(
            lead=lead,
            channel=campaign.channel,
            suppressed=lead.id in suppressed,
            attempts_last_24h=attempts.get(lead.id, 0),
            now=current,
        )
        address, problem = address_for(campaign.channel, lead)
        if lead.deleted_at is not None:
            reasons = [
                "This lead was deleted after the campaign was created.",
                *reasons,
            ]
        elif problem:
            reasons = [problem, *reasons]
        if reasons:
            recipient.status = MarketingRecipientStatus.skipped
            recipient.skip_reason = " ".join(reasons)
            campaign.skipped_count += 1
            continue
        recipient.status = MarketingRecipientStatus.sending
        recipient.claimed_at = current
        to_send.append((recipient.id, lead.id, address or ""))

    # Release the row locks before any network call.
    await session.commit()
    await session.refresh(campaign)

    # Phase 2: send.
    outcomes: dict[uuid.UUID, Optional[str]] = {}
    for recipient_id, lead_id, address in to_send:
        recipient, lead = await _load_recipient_pair(session, recipient_id, lead_id)
        outcomes[recipient_id] = await _deliver(
            campaign,
            recipient=recipient,
            lead=lead,
            address=address,
            sender=sender,
            unsubscribe_base_url=unsubscribe_base_url,
            now=current,
        )

    # Phase 3: record.
    for recipient_id, failure in outcomes.items():
        recorded = await session.get(MarketingRecipient, recipient_id)
        if recorded is None:
            continue
        if failure is None:
            recorded.status = MarketingRecipientStatus.sent
            recorded.sent_at = current
            recorded.failure_reason = None
            campaign.sent_count += 1
        else:
            recorded.status = MarketingRecipientStatus.failed
            recorded.failure_reason = failure
            campaign.failed_count += 1
    await session.commit()
    return len(rows)


async def complete_campaign(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> MarketingCampaign:
    """Mark a sending campaign completed once no queued recipients remain."""
    campaign = await get_campaign(
        session,
        organization_id=organization_id,
        project_id=project_id,
        campaign_id=campaign_id,
    )
    if campaign.status == MarketingCampaignStatus.sending:
        await session.execute(
            update(MarketingCampaign)
            .where(MarketingCampaign.id == campaign.id)
            .where(MarketingCampaign.organization_id == organization_id)
            .values(status=MarketingCampaignStatus.completed)
        )
        campaign.status = MarketingCampaignStatus.completed
    return campaign


async def cancel_campaign(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> MarketingCampaign:
    campaign = await get_campaign(
        session,
        organization_id=organization_id,
        project_id=project_id,
        campaign_id=campaign_id,
    )
    if campaign.status not in MarketingCampaignStatus.EDITABLE:
        raise CampaignConflict("Only a draft or scheduled campaign can be cancelled.")
    claimed = (
        await session.execute(
            update(MarketingCampaign)
            .where(MarketingCampaign.id == campaign.id)
            .where(MarketingCampaign.organization_id == organization_id)
            .where(MarketingCampaign.status.in_(MarketingCampaignStatus.EDITABLE))
            .values(status=MarketingCampaignStatus.cancelled)
            .returning(MarketingCampaign.id)
        )
    ).all()
    if not claimed:
        raise CampaignConflict("Only a draft or scheduled campaign can be cancelled.")
    campaign.status = MarketingCampaignStatus.cancelled

    queued = (
        await session.scalars(
            select(MarketingRecipient)
            .where(MarketingRecipient.organization_id == organization_id)
            .where(MarketingRecipient.campaign_id == campaign.id)
            .where(MarketingRecipient.status == MarketingRecipientStatus.queued)
        )
    ).all()
    for recipient in queued:
        recipient.status = MarketingRecipientStatus.skipped
        recipient.skip_reason = (
            "The campaign was cancelled before this message was sent."
        )
    campaign.skipped_count += len(queued)
    await session.flush()
    return campaign
