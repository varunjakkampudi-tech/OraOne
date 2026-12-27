"""Ownership verification for claimed channel identifiers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import HTTPException
from fastapi import status as http_status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.agent_channel import AgentChannel
from app.services.channels_service.channels import ensure_channels
from app.services.channels_service.common import log, now_utc
from app.services.egress_guard import (
    JSON_MAX_BYTES,
    STATUS_ONLY_MAX_BYTES,
    provider_request_capped,
)


# ─────────────────────────── ownership verification ───────────────────────────
#
# Claiming an identifier never routes traffic. A binding routes inbound
# webhooks only after ownership is proven, by a method that a squatter
# cannot fake:
#
# * WhatsApp / Instagram — the platform's Meta access token must be able to
#   read the claimed phone-number/account node from the Graph API. A token
#   can only read nodes belonging to the business it was issued for, so a
#   victim's id claimed by another tenant fails the check.
# * Email / voice — a one-time code is delivered to the claimed identifier
#   itself (inbox / SMS to the number) and the authenticated owner enters
#   it in the dashboard. The code is stored only as a SHA-256 hash, is
#   never returned to the claimant, and expires after 72 hours. Sending a
#   code *to* a victim proves nothing on its own; reading it back from the
#   victim's inbox/handset is the proof, and only the owner can do that.
#
# Until one of these succeeds the binding stays ``pending_verification``
# and inbound routing ignores it (fail closed).

_CHALLENGE_TTL = timedelta(hours=72)
_CHALLENGE_MAX_ATTEMPTS = 5
_META_GRAPH_VERSION = "v21.0"

VERIFICATION_INSTRUCTIONS: dict[str, str] = {
    "whatsapp": (
        "Connect this number to the platform's WhatsApp Business account in "
        "Meta, then run verification. We confirm ownership with Meta "
        "directly; messages are not routed to this agent until then."
    ),
    "instagram": (
        "Connect this account to the platform's Meta app, then run "
        "verification. We confirm ownership with Meta directly; messages "
        "are not routed to this agent until then."
    ),
    "email": (
        "We email a one-time code to this address. Enter the code here to "
        "prove you control the inbox. Messages are not routed to this "
        "agent until then."
    ),
    "voice": (
        "We text a one-time code to this number. Enter the code here to "
        "prove you control the number. Calls are not routed to this agent "
        "until then."
    ),
}


def _challenge_hash(channel: str, identifier: str, code: str) -> str:
    return hashlib.sha256(f"{channel}:{identifier}:{code}".encode()).hexdigest()


def _require_claimed_identifier(row: AgentChannel) -> str:
    if row.channel not in VERIFICATION_INSTRUCTIONS or not row.routing_identifier:
        raise HTTPException(
            http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Add the channel identifier before verifying ownership.",
        )
    return row.routing_identifier


def _mark_verified(row: AgentChannel) -> None:
    row.identifier_verified = True
    row.identifier_verified_at = now_utc()
    row.verification_challenge_hash = None
    row.verification_challenge_expires_at = None
    config = dict(row.configuration or {})
    config.pop("verification_attempts", None)
    row.configuration = config


async def _deliver_code_email(address: str, code: str) -> bool:
    """Email the challenge code to the claimed inbox. False if mail is off."""
    from app.services import email_service

    cfg = email_service._smtp_config()  # same SMTP settings as sign-in mail
    if not cfg:
        return False
    body = (
        "<p>Your OraOne channel verification code is:</p>"
        f'<p style="font-size:24px;letter-spacing:4px"><strong>{code}</strong></p>'
        "<p>Enter it in your OraOne dashboard within 72 hours to prove you "
        "control this inbox. If you did not request this, ignore this email "
        "— no messages will be routed anywhere.</p>"
    )
    try:
        return bool(
            email_service._send_via_smtp(
                to=address,
                subject="Your OraOne verification code",
                html_body=body,
                cfg=cfg,
            )
        )
    except Exception as e:  # noqa: BLE001 — report undelivered honestly
        log.warning("verification email failed (%s)", type(e).__name__)
        return False


async def _deliver_code_sms(number: str, code: str) -> bool:
    """Text the challenge code to the claimed number via Twilio."""
    from app.services.channels.config import get_channels_config

    cfg = get_channels_config()
    if not (cfg.twilio_configured and cfg.twilio_phone_number):
        return False
    url = (
        f"https://api.twilio.com/2010-04-01/Accounts/"
        f"{cfg.twilio_account_sid}/Messages.json"
    )
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await provider_request_capped(
                client,
                "POST",
                url,
                max_bytes=STATUS_ONLY_MAX_BYTES,
                auth=(cfg.twilio_account_sid, cfg.twilio_auth_token),
                data={
                    "From": cfg.twilio_phone_number,
                    "To": number,
                    "Body": (
                        f"Your OraOne verification code is {code}. "
                        "Enter it in your dashboard within 72 hours."
                    ),
                },
            )
        return resp.status_code < 300
    except Exception as e:  # noqa: BLE001 — report undelivered honestly
        log.warning("verification SMS failed (%s)", type(e).__name__)
        return False


@dataclass
class VerificationChallenge:
    channel: str
    verification_status: str
    delivered: bool
    instructions: str
    expires_at: Optional[datetime] = None


async def issue_verification_challenge(
    session: AsyncSession, agent: Agent, channel: str
) -> VerificationChallenge:
    """Start ownership proof for a claimed identifier.

    Email/voice: generate a code, store only its hash, deliver it to the
    claimed identifier. WhatsApp/Instagram: no code — proof is the Graph
    API check in :func:`verify_channel_ownership`.
    """
    from app.database.models.agent_channel import verification_status

    rows = await ensure_channels(session, agent)
    row = next((r for r in rows if r.channel == channel), None)
    if row is None:  # pragma: no cover — guarded by caller
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, detail="Unknown channel")
    identifier = _require_claimed_identifier(row)
    if row.identifier_verified:
        return VerificationChallenge(
            channel=channel,
            verification_status="verified",
            delivered=False,
            instructions="This identifier is already verified.",
        )
    instructions = VERIFICATION_INSTRUCTIONS[channel]
    if channel in ("whatsapp", "instagram"):
        return VerificationChallenge(
            channel=channel,
            verification_status=verification_status(row),
            delivered=False,
            instructions=instructions,
        )
    code = f"{secrets.randbelow(100_000_000):08d}"
    row.verification_challenge_hash = _challenge_hash(channel, identifier, code)
    row.verification_challenge_expires_at = now_utc() + _CHALLENGE_TTL
    config = dict(row.configuration or {})
    config["verification_attempts"] = 0
    row.configuration = config
    await session.flush()
    delivered = (
        await _deliver_code_email(identifier, code)
        if channel == "email"
        else await _deliver_code_sms(identifier, code)
    )
    if not delivered:
        instructions += (
            " Delivery is not configured on this deployment yet, so the "
            "code could not be sent; the channel stays unverified."
        )
    return VerificationChallenge(
        channel=channel,
        verification_status=verification_status(row),
        delivered=delivered,
        instructions=instructions,
        expires_at=row.verification_challenge_expires_at,
    )


async def _verify_via_meta_graph(row: AgentChannel, identifier: str) -> bool:
    """True when the platform Meta token can read the claimed node."""
    from app.services.channels.config import get_channels_config

    cfg = get_channels_config()
    token = (
        cfg.meta_whatsapp_access_token
        if row.channel == "whatsapp"
        else cfg.meta_instagram_access_token
    )
    if not token:
        raise HTTPException(
            http_status.HTTP_503_SERVICE_UNAVAILABLE,
            "Meta verification is not configured on this deployment yet. "
            "The channel stays unverified and no messages are routed.",
        )
    fields = (
        "id,display_phone_number,verified_name"
        if row.channel == "whatsapp"
        else "id,username"
    )
    url = f"https://graph.facebook.com/{_META_GRAPH_VERSION}/{identifier}"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await provider_request_capped(
                client,
                "GET",
                url,
                max_bytes=JSON_MAX_BYTES,
                params={"fields": fields},
                headers={"Authorization": f"Bearer {token}"},
            )
    except Exception as e:  # noqa: BLE001 — provider unreachable: stay unverified
        log.warning("meta graph verification failed (%s)", type(e).__name__)
        return False
    if resp.status_code >= 300:
        return False
    try:
        return str(resp.json().get("id") or "") == identifier
    except ValueError:
        return False


async def verify_channel_ownership(
    session: AsyncSession,
    agent: Agent,
    channel: str,
    *,
    code: Optional[str] = None,
) -> AgentChannel:
    """Complete ownership proof; raises with a plain reason when it fails."""
    rows = await ensure_channels(session, agent)
    row = next((r for r in rows if r.channel == channel), None)
    if row is None:  # pragma: no cover — guarded by caller
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, detail="Unknown channel")
    identifier = _require_claimed_identifier(row)
    if row.identifier_verified:
        return row

    if channel in ("whatsapp", "instagram"):
        if not await _verify_via_meta_graph(row, identifier):
            raise HTTPException(
                http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Meta could not confirm this identifier belongs to the "
                "connected business account. Connect it in Meta first, "
                "then verify again.",
            )
        _mark_verified(row)
        await session.flush()
        return row

    # Email / voice: code-entry proof.
    if not row.verification_challenge_hash:
        raise HTTPException(
            http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Request a verification code first.",
        )
    expires = row.verification_challenge_expires_at
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires is None or expires < now_utc():
        row.verification_challenge_hash = None
        row.verification_challenge_expires_at = None
        await session.flush()
        raise HTTPException(
            http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That verification code has expired. Request a new one.",
        )
    config = dict(row.configuration or {})
    attempts = int(config.get("verification_attempts") or 0) + 1
    config["verification_attempts"] = attempts
    row.configuration = config
    presented = _challenge_hash(channel, identifier, (code or "").strip())
    if not hmac.compare_digest(presented, row.verification_challenge_hash):
        if attempts >= _CHALLENGE_MAX_ATTEMPTS:
            row.verification_challenge_hash = None
            row.verification_challenge_expires_at = None
        await session.flush()
        raise HTTPException(
            http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That code does not match. Check the code sent to the "
            "identifier and try again.",
        )
    _mark_verified(row)
    await session.flush()
    return row
