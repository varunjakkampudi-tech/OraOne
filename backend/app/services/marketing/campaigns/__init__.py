"""Marketing campaigns: plan recipients against consent, send through the sender registry.

Planning (``create_campaign``) runs :func:`check_outbound` for every lead with the
reply window switched off (``is_reply=False``), so only consent, do-not-contact,
opt-outs, quiet hours and the daily attempt cap decide. Every skip gets a plain-language
reason that is stored on the recipient.

Sending is batched. ``begin_send`` claims the campaign with one conditional UPDATE
(only ``draft`` or ``scheduled`` can move to ``sending``), so a second send cannot
start while the first is running. ``send_next_batch`` is the worker unit: it takes a
batch of queued recipients, re-checks the policy at send time, and calls the sender
registry. A recipient is ``sent`` only when the sender returns without raising.

Services here flush but do not commit. The caller commits between batches.

Implementation lives in this package's modules (common, planning, delivery, sending);
this package re-exports every name the former single module defined
so existing imports keep working.
"""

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
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.lead import Lead
from app.database.models.marketing import (
    MarketingCampaign,
    MarketingCampaignStatus,
    MarketingChannel,
    MarketingRecipient,
    MarketingRecipientStatus,
)
from app.services import contact_policy_service
from app.services.marketing.unsubscribe import make_unsubscribe_token
from app.services.outreach_policy import (
    ContactState,
    check_outbound,
)
from app.services.visitor_service import normalize_email
from app.services.workflow_senders import OutboundNotConfigured

from app.services.marketing.campaigns.common import (
    log,
    MAX_RECIPIENTS,
    SEND_BATCH_SIZE,
    SENDING_CLAIM_TIMEOUT,
    MAX_NAME_LENGTH,
    MAX_SUBJECT_LENGTH,
    MAX_BODY_LENGTH,
    EMAIL_NO_PROVIDER_REASON,
    UNSUBSCRIBE_UNAVAILABLE_REASON,
    PROVIDER_REFUSED_REASON,
    _EMAIL_SHAPE,
    _CONSENT_STATES,
    _PLAIN_REASONS,
    CampaignError,
    CampaignNotFound,
    CampaignConflict,
    _utcnow,
    validate_campaign_input,
    address_for,
    policy_reasons,
    attempts_last_24h,
)
from app.services.marketing.campaigns.planning import (
    get_campaign,
    create_campaign,
    list_campaigns,
    get_campaign_with_recipients,
)
from app.services.marketing.campaigns.delivery import (
    MarketingDeliveryStatus,
    _as_message_id,
    receipt_advances,
    apply_delivery_receipt,
    _message_text,
    _deliver,
)
from app.services.marketing.campaigns.sending import (
    begin_send,
    _already_done_message,
    _load_recipient_pair,
    send_next_batch,
    complete_campaign,
    cancel_campaign,
)

__all__ = [
    "log",
    "MAX_RECIPIENTS",
    "SEND_BATCH_SIZE",
    "SENDING_CLAIM_TIMEOUT",
    "MAX_NAME_LENGTH",
    "MAX_SUBJECT_LENGTH",
    "MAX_BODY_LENGTH",
    "EMAIL_NO_PROVIDER_REASON",
    "UNSUBSCRIBE_UNAVAILABLE_REASON",
    "PROVIDER_REFUSED_REASON",
    "_EMAIL_SHAPE",
    "_CONSENT_STATES",
    "_PLAIN_REASONS",
    "CampaignError",
    "CampaignNotFound",
    "CampaignConflict",
    "_utcnow",
    "validate_campaign_input",
    "address_for",
    "policy_reasons",
    "attempts_last_24h",
    "get_campaign",
    "create_campaign",
    "list_campaigns",
    "get_campaign_with_recipients",
    "begin_send",
    "_already_done_message",
    "_message_text",
    "_load_recipient_pair",
    "send_next_batch",
    "MarketingDeliveryStatus",
    "_as_message_id",
    "receipt_advances",
    "apply_delivery_receipt",
    "_deliver",
    "complete_campaign",
    "cancel_campaign",
    "logging",
    "re",
    "uuid",
    "datetime",
    "timedelta",
    "timezone",
    "Any",
    "Optional",
    "Sequence",
    "func",
    "select",
    "update",
    "AsyncSession",
    "Lead",
    "MarketingCampaign",
    "MarketingCampaignStatus",
    "MarketingChannel",
    "MarketingRecipient",
    "MarketingRecipientStatus",
    "contact_policy_service",
    "make_unsubscribe_token",
    "ContactState",
    "check_outbound",
    "normalize_email",
    "OutboundNotConfigured",
]
