"""Channel rows: ensure, validate settings, update and rotate secrets."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Optional

from fastapi import HTTPException
from fastapi import status as http_status
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.agent_channel import AgentChannel, ChannelStatus
from app.database.models.widget import WidgetStatus
from app.services.channels import binding_secrets
from app.services.channels_service.common import (
    _CLAIMABLE_CONFIG_KEYS,
    _DIGITS_RE,
    _E164_RE,
    _EMAIL_RE,
    _REQUIRED_TO_ENABLE,
    _SETTING_LABEL,
    CHANNEL_DEFS,
    CHANNEL_SETTING_FIELDS,
    _migrate_telegram_bot_token,
    now_utc,
)
from app.services import widget_service
from app.services.channels_service.widget import ensure_widget


# ─────────────────────────── channels ───────────────────────────


async def ensure_channels(session: AsyncSession, agent: Agent) -> list[AgentChannel]:
    """Find-or-create an AgentChannel row for every supported channel.

    Existing rows (e.g. a channel configured elsewhere) are preserved.
    Uses ``INSERT ... ON CONFLICT DO NOTHING`` for the missing rows so
    concurrent calls for the same agent (e.g. two components mounting at
    once) can't race on the unique ``(agent_id, channel)`` constraint and
    raise an IntegrityError.
    Returns the rows in CHANNEL_DEFS order.
    """
    existing = {
        c.channel: c
        for c in (
            await session.scalars(
                select(AgentChannel).where(AgentChannel.agent_id == agent.id)
            )
        ).all()
    }
    missing = [d for d in CHANNEL_DEFS if d["channel"] not in existing]
    if missing:
        stmt = (
            pg_insert(AgentChannel)
            .values(
                [
                    {
                        "organization_id": agent.organization_id,
                        "project_id": agent.project_id,
                        "agent_id": agent.id,
                        "channel": d["channel"],
                        "enabled": bool(d["default_enabled"]),
                        "status": ChannelStatus.active
                        if d["default_enabled"]
                        else ChannelStatus.disabled,
                        "provider": d.get("provider"),
                        "configuration": {},
                    }
                    for d in missing
                ]
            )
            .on_conflict_do_nothing(index_elements=["agent_id", "channel"])
        )
        await session.execute(stmt)
        await session.flush()
        existing = {
            c.channel: c
            for c in (
                await session.scalars(
                    select(AgentChannel).where(AgentChannel.agent_id == agent.id)
                )
            ).all()
        }
    return [existing[d["channel"]] for d in CHANNEL_DEFS]


def validate_channel_settings(
    channel: str, settings: dict[str, Any]
) -> dict[str, Optional[str]]:
    """Validate the settings a user sent for one channel. Raises 422 on any problem.

    Only fields the channel accepts are allowed. A ``None`` or empty value clears the
    field. Returns the normalised values for the fields that were sent.
    """
    allowed = CHANNEL_SETTING_FIELDS.get(channel, frozenset())
    cleaned: dict[str, Optional[str]] = {}
    for key, raw in settings.items():
        if key not in allowed:
            raise HTTPException(
                http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{key} does not apply to the {channel} channel.",
            )
        if raw is None:
            cleaned[key] = None
            continue
        value = str(raw).strip()
        if value == "":
            cleaned[key] = None
            continue
        if key in ("phone_number_id", "instagram_account_id"):
            label = (
                "Phone number ID"
                if key == "phone_number_id"
                else "Instagram account ID"
            )
            if not _DIGITS_RE.fullmatch(value):
                raise HTTPException(
                    http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"{label} must contain digits only (5 to 32 digits).",
                )
        elif key == "phone_number":
            if not _E164_RE.fullmatch(value):
                raise HTTPException(
                    http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Phone number must be in international format, like +14155550123.",
                )
        elif key == "inbound_address":
            value = value.lower()
            if len(value) > 254 or not _EMAIL_RE.fullmatch(value):
                raise HTTPException(
                    http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Inbound address must be a valid email address.",
                )
        cleaned[key] = value
    return cleaned


async def _assert_identifier_not_claimed(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    channel: str,
    identifiers: dict[str, str],
    exclude_row_id: Optional[uuid.UUID] = None,
) -> None:
    """Reject routing identifiers that any other binding already claims.

    Inbound webhooks are unauthenticated and route purely by these
    identifiers, so a second claim — by another organization *or* another
    agent in the same organization — would hijack or split traffic. The
    database unique constraint on (channel, routing_identifier) is the
    race-safe backstop; this check gives the clean 409 in the common case
    and also catches legacy rows whose identifier lives only in
    ``configuration`` / ``phone_number``.
    """
    for key, value in identifiers.items():
        if not value:
            continue
        conditions = [AgentChannel.routing_identifier == value]
        if key == "phone_number":
            conditions.append(AgentChannel.phone_number == value)
        elif key in _CLAIMABLE_CONFIG_KEYS:
            conditions.append(AgentChannel.configuration[key].astext == value)
        else:  # pragma: no cover — only claimable keys are passed in
            continue
        query = (
            select(AgentChannel.id)
            .where(AgentChannel.channel == channel)
            .where(or_(*conditions))
            .limit(1)
        )
        if exclude_row_id is not None:
            query = query.where(AgentChannel.id != exclude_row_id)
        clash = await session.scalar(query)
        if clash is not None:
            raise HTTPException(
                http_status.HTTP_409_CONFLICT,
                "This phone number or account ID is already in use by another organization.",
            )


def _routing_identifier_for(
    channel: str, config: dict[str, Any], phone_number: Optional[str]
) -> Optional[str]:
    """Canonical claim value for a binding, or None for non-routing channels."""
    if channel == "whatsapp":
        return (config.get("phone_number_id") or None) and str(
            config["phone_number_id"]
        )
    if channel == "instagram":
        return (config.get("instagram_account_id") or None) and str(
            config["instagram_account_id"]
        )
    if channel == "email":
        value = config.get("inbound_address")
        return str(value).lower() if value else None
    if channel == "voice":
        return phone_number or None
    return None


@dataclass
class IssuedSecret:
    """A secret generated by the server. Returned once, never stored in plaintext."""

    name: str
    value: str


@dataclass
class ChannelChange:
    row: AgentChannel
    issued_secret: Optional[IssuedSecret] = None


async def update_channel(
    session: AsyncSession,
    agent: Agent,
    channel: str,
    *,
    enabled: Optional[bool] = None,
    status: Optional[str] = None,
    provider: Optional[str] = None,
    settings: Optional[dict[str, Any]] = None,
) -> ChannelChange:
    """Apply a validated change to one channel row.

    ``settings`` holds only the user-settable fields for this channel (see
    ``CHANNEL_SETTING_FIELDS``). Secrets are issued here when a secret-bearing
    channel is switched on for the first time; the value is returned once in
    the ``ChannelChange`` and stored encrypted.
    """
    rows = await ensure_channels(session, agent)
    row = next((r for r in rows if r.channel == channel), None)
    if row is None:  # pragma: no cover — guarded by caller
        raise ValueError(f"Unknown channel {channel!r}")

    cleaned = validate_channel_settings(channel, settings or {})
    config = dict(row.configuration or {})
    phone_number_after = row.phone_number
    if "phone_number" in cleaned:
        phone_number_after = cleaned["phone_number"]
    if channel == "voice" and phone_number_after:
        await _assert_identifier_not_claimed(
            session,
            organization_id=agent.organization_id,
            channel=channel,
            identifiers={"phone_number": phone_number_after},
            exclude_row_id=row.id,
        )
    claimable = {k: v for k, v in cleaned.items() if k in _CLAIMABLE_CONFIG_KEYS and v}
    if claimable:
        await _assert_identifier_not_claimed(
            session,
            organization_id=agent.organization_id,
            channel=channel,
            identifiers=claimable,
            exclude_row_id=row.id,
        )

    # Work out the final state on local copies first. Every refusal below happens before the
    # row is changed, so a rejected request leaves nothing half-applied.
    for key, value in cleaned.items():
        if key == "phone_number":
            continue  # stored on the phone_number column, not in configuration
        if value:
            config[key] = value
        else:
            config.pop(key, None)

    issued: Optional[IssuedSecret] = None
    if enabled is True:
        if channel == "telegram":
            raise HTTPException(
                http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Telegram can't be turned on from this page yet. Its bot token is set on the server.",
            )
        required = _REQUIRED_TO_ENABLE.get(channel)
        if required is not None:
            has_value = (
                bool(phone_number_after)
                if required == "phone_number"
                else bool(config.get(required))
            )
            if not has_value:
                raise HTTPException(
                    http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"Add the {_SETTING_LABEL[required]} before turning this channel on.",
                )
        secret_name = binding_secrets.SECRET_NAME_BY_CHANNEL.get(channel)
        if secret_name and not binding_secrets.has_secret(config, secret_name):
            secret = binding_secrets.generate_secret()
            config = binding_secrets.with_secret(config, secret_name, secret)
            issued = IssuedSecret(name=secret_name, value=secret)

    if channel == "telegram":
        # The bot token is provisioned on the server, never via settings;
        # any legacy plaintext copy is encrypted (and hash-indexed) here.
        config = _migrate_telegram_bot_token(config)
    if "phone_number" in cleaned:
        row.phone_number = phone_number_after or None
    row.configuration = config

    # Canonical claim + ownership state. Changing the identifier always
    # resets verification: proof for the old value says nothing about the
    # new one, and inbound routing ignores unverified bindings.
    identifier_after = _routing_identifier_for(channel, config, phone_number_after)
    if identifier_after != row.routing_identifier:
        row.routing_identifier = identifier_after
        row.identifier_verified = False
        row.identifier_verified_at = None
        row.verification_challenge_hash = None
        row.verification_challenge_expires_at = None

    if enabled is not None:
        row.enabled = bool(enabled)
        # Keep status coherent with the toggle unless the caller overrides it.
        if status is None:
            row.status = ChannelStatus.active if enabled else ChannelStatus.disabled
    if status is not None and status in ChannelStatus.ALL:
        row.status = status
    if provider is not None:
        row.provider = provider or None

    # Toggling the embeddable channels publishes/pauses the backing widget so
    # the one-line embed goes live the moment "Website Widget" is enabled.
    if channel in ("widget", "chat"):
        widget = await ensure_widget(session, agent)
        if enabled is True and widget.status != WidgetStatus.published:
            prior_status = widget.status
            widget.status = WidgetStatus.published
            widget.published_at = now_utc()
            widget_service.enqueue_widget_installed(
                session, widget, prior_status=prior_status
            )
        elif enabled is False:
            # Only pause if NO embeddable channel remains enabled.
            others = [
                r
                for r in rows
                if r.channel in ("widget", "chat") and r.channel != channel
            ]
            if not any(o.enabled for o in others):
                widget.status = WidgetStatus.paused
    try:
        await session.flush()
    except IntegrityError as exc:
        # Lost a claim race: the (channel, routing_identifier) unique
        # constraint is the backstop when two tenants claim at once.
        await session.rollback()
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            "This phone number or account ID is already in use by another organization.",
        ) from exc
    return ChannelChange(row=row, issued_secret=issued)


async def rotate_secret(
    session: AsyncSession, agent: Agent, channel: str
) -> tuple[IssuedSecret, AgentChannel]:
    """Replace a channel's secret with a new one. The old secret stops working at once.

    Only channels that carry a per-binding secret can rotate. Email uses a single
    deployment-wide secret, so it is refused here with an explanation.
    """
    secret_name = binding_secrets.SECRET_NAME_BY_CHANNEL.get(channel)
    if secret_name is None:
        if channel == "email":
            raise HTTPException(
                http_status.HTTP_400_BAD_REQUEST,
                "Email uses one secret for the whole deployment, so there is nothing to rotate here.",
            )
        raise HTTPException(
            http_status.HTTP_400_BAD_REQUEST,
            f"The {channel} channel does not have a secret to rotate.",
        )
    rows = await ensure_channels(session, agent)
    row = next((r for r in rows if r.channel == channel), None)
    if row is None:  # pragma: no cover — ensure_channels always returns every channel
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, detail="Unknown channel")
    secret = binding_secrets.generate_secret()
    row.configuration = binding_secrets.with_secret(
        row.configuration, secret_name, secret
    )
    return IssuedSecret(name=secret_name, value=secret), row
