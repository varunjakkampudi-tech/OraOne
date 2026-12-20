"""Shared router, catalog wording and tenant-scoped lookups for the
integrations API. Import from ``app.api.integrations.routes`` unless
you are working inside the package."""

from __future__ import annotations

import logging
import uuid
from typing import Optional

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors import registry
from app.database.models.integration import (
    Integration,
    IntegrationStatus,
)
from app.schemas.integrations import ProviderCatalogItem
from app.services import oauth_service

log = logging.getLogger("app.integrations")


router = APIRouter(tags=["integrations"])


_LIVE_STATUSES = {IntegrationStatus.connected, IntegrationStatus.syncing}


_SETUP_MESSAGES = {
    registry.SETUP_CONNECTED: "Connected to this workspace.",
    registry.SETUP_NOT_CONNECTED: "Ready to connect. You will be asked to approve access at {name}.",
    registry.SETUP_REQUIRES_ACCOUNT_SETUP: (
        "Not configured yet. An administrator must add the OAuth app credentials for "
        "{name} on the server before it can be connected. Nothing has been connected."
    ),
    registry.SETUP_PLANNED: "Planned. This connector is not available yet.",
}


_WEBHOOK_SETUP_MESSAGE = (
    "{name} has no OAuth connection. Nothing is linked here. Send events to it from the "
    "Webhooks page instead."
)


def _catalog_item(spec) -> ProviderCatalogItem:
    return ProviderCatalogItem(
        provider=spec.provider,
        name=spec.name,
        category=spec.category,
        type=spec.type.value,
        auth=spec.auth,
        icon=spec.icon,
        color=spec.color,
        description=spec.description,
        available=spec.available,
        sync_available=spec.sync_available,
        required_settings=oauth_service.required_settings(spec.provider),
    )


def _setup_message(spec, setup: str) -> str:
    if spec.auth == "webhook" and setup == registry.SETUP_NOT_CONNECTED:
        return _WEBHOOK_SETUP_MESSAGE.format(name=spec.name)
    return _SETUP_MESSAGES[setup].format(name=spec.name)


def _not_configured_detail(spec) -> str:
    """503 text for a missing OAuth app. Lists setting names only, never values."""
    names = ", ".join(oauth_service.required_settings(spec.provider))
    return (
        f"{_SETUP_MESSAGES[registry.SETUP_REQUIRES_ACCOUNT_SETUP].format(name=spec.name)} "
        f"Required settings: {names}."
    )


async def _integration_for_org(
    session: AsyncSession, *, integration_id: uuid.UUID, organization_id: uuid.UUID
) -> Optional[Integration]:
    return await session.scalar(
        select(Integration)
        .where(Integration.id == integration_id)
        .where(Integration.organization_id == organization_id)
        .where(Integration.deleted_at.is_(None))
    )


async def _by_provider(
    session: AsyncSession, *, provider: str, organization_id: uuid.UUID
) -> Optional[Integration]:
    return await session.scalar(
        select(Integration)
        .where(Integration.provider == provider)
        .where(Integration.organization_id == organization_id)
        .where(Integration.deleted_at.is_(None))
    )
