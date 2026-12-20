"""Marketing campaigns: creating and reading campaigns and recipients."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import (
    Optional,
    Sequence,
)
from sqlalchemy import select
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
    MAX_RECIPIENTS,
    CampaignError,
    CampaignNotFound,
    _utcnow,
    validate_campaign_input,
    address_for,
    policy_reasons,
    attempts_last_24h,
)


async def get_campaign(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> MarketingCampaign:
    campaign = await session.scalar(
        select(MarketingCampaign)
        .where(MarketingCampaign.id == campaign_id)
        .where(MarketingCampaign.organization_id == organization_id)
        .where(MarketingCampaign.project_id == project_id)
    )
    if campaign is None:
        raise CampaignNotFound("Campaign not found.")
    return campaign


async def create_campaign(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    created_by: Optional[uuid.UUID],
    name: str,
    channel: str,
    subject: Optional[str],
    body: str,
    lead_ids: Sequence[uuid.UUID],
    now: Optional[datetime] = None,
    org_timezone: str = "UTC",
) -> MarketingCampaign:
    """Create a draft campaign and plan one recipient per lead. Returns the campaign."""
    validate_campaign_input(
        name=name, channel=channel, subject=subject, body=body, lead_ids=lead_ids
    )
    current = now or _utcnow()
    unique_ids = list(dict.fromkeys(lead_ids))

    leads = list(
        (
            await session.scalars(
                select(Lead)
                .where(Lead.organization_id == organization_id)
                .where(Lead.project_id == project_id)
                .where(Lead.deleted_at.is_(None))
                .where(Lead.id.in_(unique_ids))
            )
        ).all()
    )
    if len(leads) != len(unique_ids):
        raise CampaignError(
            "Some of the chosen leads are not in this workspace any more. Refresh the list and try again."
        )

    suppressed = await contact_policy_service.suppressed_lead_ids(
        session, organization_id=organization_id, leads=leads, channel=channel
    )
    attempts = await attempts_last_24h(
        session, organization_id=organization_id, lead_ids=unique_ids, now=current
    )

    campaign = MarketingCampaign(
        id=uuid.uuid4(),
        organization_id=organization_id,
        project_id=project_id,
        name=name.strip(),
        channel=channel,
        subject=(subject or "").strip() or None,
        body=body,
        status=MarketingCampaignStatus.draft,
        created_by=created_by,
        sent_count=0,
        skipped_count=0,
        failed_count=0,
    )
    session.add(campaign)

    skipped = 0
    by_id = {lead.id: lead for lead in leads}
    for lead_id in unique_ids:
        lead = by_id[lead_id]
        address, problem = address_for(channel, lead)
        reasons = (
            [problem]
            if problem
            else policy_reasons(
                lead=lead,
                channel=channel,
                suppressed=lead.id in suppressed,
                attempts_last_24h=attempts.get(lead.id, 0),
                now=current,
                org_timezone=org_timezone,
            )
        )
        recipient = MarketingRecipient(
            id=uuid.uuid4(),
            organization_id=organization_id,
            campaign_id=campaign.id,
            lead_id=lead.id,
            status=MarketingRecipientStatus.skipped
            if reasons
            else MarketingRecipientStatus.queued,
            skip_reason=" ".join(reasons) if reasons else None,
            failure_reason=None,
            sent_at=None,
        )
        session.add(recipient)
        if reasons:
            skipped += 1
    campaign.skipped_count = skipped
    await session.flush()
    return campaign


async def list_campaigns(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    limit: int = 100,
) -> list[MarketingCampaign]:
    rows = await session.scalars(
        select(MarketingCampaign)
        .where(MarketingCampaign.organization_id == organization_id)
        .where(MarketingCampaign.project_id == project_id)
        .order_by(MarketingCampaign.created_at.desc(), MarketingCampaign.id)
        .limit(limit)
    )
    return list(rows.all())


async def get_campaign_with_recipients(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> tuple[
    MarketingCampaign,
    list[tuple[MarketingRecipient, Optional[str], Optional[str], Optional[str]]],
]:
    """The campaign and its recipients with lead name, email and phone for the breakdown."""
    campaign = await get_campaign(
        session,
        organization_id=organization_id,
        project_id=project_id,
        campaign_id=campaign_id,
    )
    rows = (
        await session.execute(
            select(MarketingRecipient, Lead.name, Lead.email, Lead.phone)
            .join(Lead, Lead.id == MarketingRecipient.lead_id)
            .where(MarketingRecipient.organization_id == organization_id)
            .where(MarketingRecipient.campaign_id == campaign.id)
            .order_by(MarketingRecipient.id)
            .limit(MAX_RECIPIENTS)
        )
    ).all()
    return campaign, [tuple(row) for row in rows]
