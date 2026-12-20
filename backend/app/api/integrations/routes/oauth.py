"""OAuth state signing, provider connect and the OAuth callback."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
import uuid
from typing import Optional

import jwt as jose_jwt
from fastapi import (
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import RedirectResponse
from jwt.exceptions import InvalidTokenError as JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.integrations.routes.common import (
    _WEBHOOK_SETUP_MESSAGE,
    _by_provider,
    _not_configured_detail,
    log,
    router,
)
from app.connectors import registry
from app.connectors.base import ConnectorError
from app.core import crypto
from app.database.models.integration import (
    ConnectionType,
    Integration,
    IntegrationStatus,
)
from app.database.models.project import Project
from app.database.session import get_db
from app.middleware.org_context import require_role
from app.middleware.project_context import (
    ProjectContext,
    get_current_project,
)
from app.schemas.integrations import (
    ConnectRequest,
    ConnectResponse,
    IntegrationRead,
)
from app.services import oauth_service
from app.services.audit import audit
from app.services.cache import get_shared_cache

# The OAuth callback is unauthenticated (it's a browser redirect from the
# provider), so we cannot trust query params for the org. Instead we mint a
# short-lived signed token at connect-time that carries the org/user, and
# verify its signature in the callback.
_STATE_TTL_SECONDS = 600


_STATE_ALG = "HS256"


def _connection_mode(*, mock_requested: bool, real_oauth_ready: bool, environment: str):
    """Only real configured connections are accepted. Simulations belong in tests."""
    if not mock_requested and real_oauth_ready:
        return ConnectionType.oauth
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="This integration is not configured for a real connection.",
    )


def _state_secret() -> str:
    secret = os.environ.get("SECRET_KEY") or os.environ.get("JWT_SECRET_KEY")
    if not secret:
        raise RuntimeError(
            "Cannot sign OAuth state: set SECRET_KEY or JWT_SECRET_KEY. "
            "Refusing to use an insecure hardcoded fallback."
        )
    return secret


# The state is also bound to the browser that started the flow. Connect sets a random
# nonce in an httpOnly cookie and puts only its hash in the signed state. The callback
# must present the cookie before it exchanges the code. A missing cookie fails closed.
_NONCE_COOKIE = "oraone_oauth_nonce"


_NONCE_COOKIE_PATH = "/api/integrations"


def _nonce_hash(nonce: str) -> str:
    return hashlib.sha256(nonce.encode()).hexdigest()


def _cookie_secure() -> bool:
    """Secure cookies everywhere except explicit development/test."""
    from app.core.config import settings

    return settings.is_production


def issue_oauth_state(
    *,
    provider: str,
    organization_id: uuid.UUID,
    user_id,
    nonce_hash: Optional[str] = None,
) -> str:
    now = int(time.time())
    claims = {
        "provider": provider,
        "org": str(organization_id),
        "sub": str(user_id),
        "iat": now,
        "exp": now + _STATE_TTL_SECONDS,
    }
    if nonce_hash:
        claims["nonce_hash"] = nonce_hash
    token = jose_jwt.encode(claims, _state_secret(), algorithm=_STATE_ALG)
    get_shared_cache("oauth-state").set(
        f"state:{hashlib.sha256(token.encode()).hexdigest()}",
        claims,
        ttl_seconds=_STATE_TTL_SECONDS,
    )
    return token


def verify_oauth_state(token: str) -> dict:
    claims = jose_jwt.decode(token, _state_secret(), algorithms=[_STATE_ALG])
    cached = get_shared_cache("oauth-state").consume(
        f"state:{hashlib.sha256(token.encode()).hexdigest()}"
    )
    if cached is None or cached != claims:
        raise JWTError("OAuth state is missing, expired, or already consumed")
    return claims


def _frontend_url() -> str:
    return os.environ.get("FRONTEND_URL", "http://localhost:3000").rstrip("/")


# Where the browser lands after an OAuth round trip. This is the live Studio
# page; the /app pages are a static sample and never reflect real connections.
_STUDIO_INTEGRATIONS_PATH = "/studio/integrations"


@router.post(
    "/api/integrations/connect",
    response_model=ConnectResponse,
    summary="Connect a provider (OAuth or mock)",
    dependencies=[Depends(require_role("owner", "admin"))],
)
async def connect_integration(
    payload: ConnectRequest,
    response: Response,
    pctx: ProjectContext = Depends(get_current_project),
    session: AsyncSession = Depends(get_db),
) -> ConnectResponse:
    ctx = pctx.org
    spec = registry.get_spec(payload.provider)
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown provider {payload.provider!r}.",
        )

    from app.core.config import settings

    environment = settings.environment
    if not spec.available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{spec.name} is planned and cannot be connected yet.",
        )
    if spec.auth == "webhook":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_WEBHOOK_SETUP_MESSAGE.format(name=spec.name),
        )
    if not payload.mock and not oauth_service.is_configured(payload.provider):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_not_configured_detail(spec),
        )
    real_oauth_ready = spec.available and oauth_service.is_configured(payload.provider)
    connection_type = _connection_mode(
        mock_requested=payload.mock,
        real_oauth_ready=real_oauth_ready,
        environment=environment,
    )
    use_real = connection_type == ConnectionType.oauth

    # Real OAuth, first leg: hand back an authorize URL for the browser.
    if use_real and not payload.code:
        nonce = secrets.token_urlsafe(32)
        state = issue_oauth_state(
            provider=payload.provider,
            organization_id=ctx.organization_id,
            user_id=ctx.user_id,
            nonce_hash=_nonce_hash(nonce),
        )
        try:
            url = oauth_service.build_authorize_url(payload.provider, state=state)
        except ConnectorError as e:
            log.warning("connector authorize-url failed: %s", e)
            raise HTTPException(
                status_code=502,
                detail="The integration provider could not start sign-in. Try again.",
            ) from e
        response.set_cookie(
            _NONCE_COOKIE,
            nonce,
            max_age=_STATE_TTL_SECONDS,
            path=_NONCE_COOKIE_PATH,
            httponly=True,
            secure=_cookie_secure(),
            samesite="lax",
        )
        return ConnectResponse(authorize_url=url)

    # Resolve tokens — real OAuth or explicitly requested local/test mock.
    try:
        if use_real:
            result = oauth_service.complete_connect(payload.provider, code=payload.code)
        else:
            connector = registry.get_connector_for_provider(payload.provider)
            result = connector.connect(code=payload.code)
    except ConnectorError as e:
        log.warning("connector connect failed: %s", e)
        raise HTTPException(
            status_code=502,
            detail="Connection failed. Check the provider sign-in and try again.",
        ) from e

    row = await _by_provider(
        session, provider=payload.provider, organization_id=ctx.organization_id
    )
    if row is None:
        row = Integration(
            organization_id=ctx.organization_id,
            project_id=pctx.project_id,
            provider=spec.provider,
            category=spec.category,
            type=spec.type,
        )
        session.add(row)

    row.connection_type = connection_type
    row.status = IntegrationStatus.connected
    row.access_token = crypto.encrypt(result.access_token)
    row.refresh_token = crypto.encrypt(result.refresh_token)
    row.token_expires_at = result.token_expires_at
    row.external_account = result.external_account
    if payload.config:
        row.config = {**(row.config or {}), **payload.config}
    if result.config:
        row.config = {**(row.config or {}), **result.config}
    row.last_error = None

    await session.commit()
    await session.refresh(row)

    audit(
        "connect",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(ctx.organization_id),
        user_id=str(ctx.user_id),
        after={
            "provider": row.provider,
            "connection_type": row.connection_type.value,
            "external_account": row.external_account,
        },
    )
    return ConnectResponse(integration=IntegrationRead.model_validate(row.__dict__))


@router.get(
    "/api/integrations/oauth/callback",
    summary="OAuth redirect target for providers other than Google Drive",
    include_in_schema=False,
)
@router.get(
    "/api/integrations/google/callback",
    summary="Google OAuth redirect target — completes the connection",
    include_in_schema=False,
)
async def google_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    session: AsyncSession = Depends(get_db),
):
    """Browser redirect target for Google OAuth.

    Verifies the signed ``state`` (which binds the flow to an org/user),
    exchanges the authorization code for tokens, persists the connection
    with encrypted secrets, then bounces the browser back to the app.
    """
    base = f"{_frontend_url()}{_STUDIO_INTEGRATIONS_PATH}"

    if error:
        return RedirectResponse(f"{base}?error=provider_denied", status_code=302)
    if not code or not state:
        return RedirectResponse(f"{base}?error=missing_code", status_code=302)

    try:
        claims = verify_oauth_state(state)
    except JWTError:
        return RedirectResponse(f"{base}?error=invalid_state", status_code=302)

    provider = claims.get("provider", "google_drive")
    try:
        organization_id = uuid.UUID(str(claims["org"]))
    except (KeyError, ValueError):
        return RedirectResponse(f"{base}?error=invalid_state", status_code=302)
    user_id = claims.get("sub", "system")

    # Fail closed: the browser that started the flow must present its nonce cookie.
    bound_hash = claims.get("nonce_hash")
    cookie_nonce = request.cookies.get(_NONCE_COOKIE)
    if (
        not bound_hash
        or not cookie_nonce
        or not hmac.compare_digest(_nonce_hash(cookie_nonce), str(bound_hash))
    ):
        log.warning("oauth callback refused: nonce cookie missing or mismatched")
        return RedirectResponse(f"{base}?error=invalid_state", status_code=302)

    spec = registry.get_spec(provider)
    if spec is None or not spec.available:
        return RedirectResponse(f"{base}?error=unknown_provider", status_code=302)
    if not oauth_service.is_configured(provider):
        return RedirectResponse(f"{base}?error=not_configured", status_code=302)

    try:
        result = oauth_service.complete_connect(provider, code=code)
    except ConnectorError as e:
        log.warning("oauth token exchange failed for %s: %s", provider, e)
        return RedirectResponse(f"{base}?error=token_exchange_failed", status_code=302)

    row = await _by_provider(
        session, provider=provider, organization_id=organization_id
    )
    if row is None:
        default_project_id = await session.scalar(
            select(Project.id)
            .where(Project.organization_id == organization_id)
            .where(Project.deleted_at.is_(None))
            .where(Project.is_default.is_(True))
        )
        row = Integration(
            organization_id=organization_id,
            project_id=default_project_id,
            provider=spec.provider,
            category=spec.category,
            type=spec.type,
        )
        session.add(row)

    row.connection_type = ConnectionType.oauth
    row.status = IntegrationStatus.connected
    row.access_token = crypto.encrypt(result.access_token)
    row.refresh_token = crypto.encrypt(result.refresh_token)
    row.token_expires_at = result.token_expires_at
    row.external_account = result.external_account
    if result.config:
        row.config = {**(row.config or {}), **result.config}
    row.last_error = None

    await session.commit()
    await session.refresh(row)

    audit(
        "connect",
        resource="integration",
        resource_id=str(row.id),
        organization_id=str(organization_id),
        user_id=str(user_id),
        after={
            "provider": row.provider,
            "connection_type": row.connection_type.value,
            "external_account": row.external_account,
        },
    )
    done = RedirectResponse(f"{base}?connected={provider}", status_code=302)
    done.delete_cookie(_NONCE_COOKIE, path=_NONCE_COOKIE_PATH)
    return done
