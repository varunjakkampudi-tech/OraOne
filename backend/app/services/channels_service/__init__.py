"""Channels & Deploy service — the customer-facing surface of the Universal Agent.

One agent serves many channels (Website Chat, Widget, WhatsApp, SMS, API,
Webhooks, Forms). This module is the single source of truth for:

* ensuring an :class:`AgentChannel` row exists for every supported channel,
* enabling / disabling / configuring a channel,
* ensuring a backing :class:`Widget` (public_key) for the embeddable channels,
* assembling everything a developer needs to *deploy*: the one-line embed,
  the npm package, the JS SDK, and copy-paste install guides for every major
  web platform,
* managing the domain allow-list, and
* verifying a live installation from widget telemetry.

Nothing here duplicates AI logic — answers still flow through the existing
AgentRuntime / RAG / widget pipeline. This only wires the agent to its
delivery surfaces.

The implementation lives in this package's modules (common, channels,
verification, widget, deploy); this package re-exports every name the
former single module exposed so existing imports keep working.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import sys
import types
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException
from fastapi import status as http_status
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.database.models.agent import Agent
from app.database.models.agent_channel import AgentChannel, ChannelStatus
from app.database.models.widget import Widget, WidgetStatus, WidgetType
from app.database.models.widget_domain import WidgetDomain
from app.database.models.widget_event import WidgetEvent
from app.services import widget_service
from app.services.channels import binding_secrets
from app.services.channels_service import channels as _channels_module
from app.services.channels_service import common as _common_module
from app.services.channels_service import deploy as _deploy_module
from app.services.channels_service import verification as _verification_module
from app.services.channels_service import widget as _widget_module
from app.services.channels_service.channels import (
    ChannelChange,
    IssuedSecret,
    _assert_identifier_not_claimed,
    _routing_identifier_for,
    ensure_channels,
    rotate_secret,
    update_channel,
    validate_channel_settings,
)
from app.services.channels_service.common import (
    _CHANNEL_BY_KEY,
    _CLAIMABLE_CONFIG_KEYS,
    _DIGITS_RE,
    _E164_RE,
    _EMAIL_RE,
    _REQUIRED_TO_ENABLE,
    _SETTING_LABEL,
    CHANNEL_DEFS,
    CHANNEL_SETTING_FIELDS,
    _migrate_telegram_bot_token,
    is_valid_channel,
    log,
    now_utc,
    store_telegram_bot_token,
)
from app.services.channels_service.deploy import (
    build_deploy_info,
    build_snippets,
    install_guides,
    sdk_methods,
    trigger_snippets,
)
from app.services.channels_service.verification import (
    _CHALLENGE_MAX_ATTEMPTS,
    _CHALLENGE_TTL,
    _META_GRAPH_VERSION,
    VERIFICATION_INSTRUCTIONS,
    VerificationChallenge,
    _challenge_hash,
    _deliver_code_email,
    _deliver_code_sms,
    _mark_verified,
    _require_claimed_identifier,
    _verify_via_meta_graph,
    issue_verification_challenge,
    verify_channel_ownership,
)
from app.services.channels_service.widget import (
    _new_key,
    ensure_widget,
    get_domains,
    set_domains,
    verify_installation,
)

_SUBMODULES = (
    _common_module,
    _channels_module,
    _verification_module,
    _widget_module,
    _deploy_module,
)


class _ChannelsServiceModule(types.ModuleType):
    """Propagate attribute sets to submodules.

    Callers and tests patch names on ``app.services.channels_service``
    (e.g. ``ensure_channels``, ``_deliver_code_email``); the functions
    that call those names live in submodules and resolve them from their
    own module globals, so a patch on the package must reach them.
    """

    def __setattr__(self, name: str, value: Any) -> None:
        super().__setattr__(name, value)
        for module in _SUBMODULES:
            if hasattr(module, name):
                setattr(module, name, value)

    def __delattr__(self, name: str) -> None:
        super().__delattr__(name)
        for module in _SUBMODULES:
            if hasattr(module, name):
                delattr(module, name)


sys.modules[__name__].__class__ = _ChannelsServiceModule

__all__ = [
    "Agent",
    "AgentChannel",
    "Any",
    "AsyncSession",
    "CHANNEL_DEFS",
    "CHANNEL_SETTING_FIELDS",
    "ChannelChange",
    "ChannelStatus",
    "HTTPException",
    "IntegrityError",
    "IssuedSecret",
    "Optional",
    "VERIFICATION_INSTRUCTIONS",
    "VerificationChallenge",
    "Widget",
    "WidgetDomain",
    "WidgetEvent",
    "WidgetStatus",
    "WidgetType",
    "_CHANNEL_BY_KEY",
    "_CHALLENGE_MAX_ATTEMPTS",
    "_CHALLENGE_TTL",
    "_CLAIMABLE_CONFIG_KEYS",
    "_DIGITS_RE",
    "_E164_RE",
    "_EMAIL_RE",
    "_META_GRAPH_VERSION",
    "_REQUIRED_TO_ENABLE",
    "_SETTING_LABEL",
    "_assert_identifier_not_claimed",
    "_challenge_hash",
    "_deliver_code_email",
    "_deliver_code_sms",
    "_mark_verified",
    "_migrate_telegram_bot_token",
    "_new_key",
    "_require_claimed_identifier",
    "_routing_identifier_for",
    "_verify_via_meta_graph",
    "binding_secrets",
    "build_deploy_info",
    "build_snippets",
    "crypto",
    "dataclass",
    "datetime",
    "ensure_channels",
    "ensure_widget",
    "func",
    "get_domains",
    "hashlib",
    "hmac",
    "http_status",
    "install_guides",
    "is_valid_channel",
    "issue_verification_challenge",
    "log",
    "logging",
    "now_utc",
    "or_",
    "pg_insert",
    "re",
    "rotate_secret",
    "sdk_methods",
    "secrets",
    "select",
    "set_domains",
    "store_telegram_bot_token",
    "timedelta",
    "timezone",
    "trigger_snippets",
    "update_channel",
    "uuid",
    "validate_channel_settings",
    "verify_channel_ownership",
    "verify_installation",
    "widget_service",
]
