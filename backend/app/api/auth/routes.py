"""Authentication API.

Endpoints:
    POST /api/auth/email-code/request   email a one-time sign-in code
    POST /api/auth/email-code/verify    exchange the code for a session
    GET  /api/auth/captcha-config       Turnstile widget configuration
    POST /api/auth/email-change/request email a code to the new address
    POST /api/auth/email-change/verify  confirm the new address, sign out everywhere
    POST /api/auth/dev-login            development-only password sign-in
    POST /api/auth/refresh              rotate the session
    POST /api/auth/logout               end this session
    POST /api/auth/logout-all           end every session for the caller
    GET  /api/auth/sessions             list the caller's live sessions
    DELETE /api/auth/sessions/{id}      revoke one of the caller's sessions
    GET  /api/auth/me                   profile of the signed-in user
    PATCH /api/auth/profile             update the display name
    GET  /api/auth/identity             provision and read the account identity
    GET  /api/auth/account/export       export the caller's own account data
    DELETE /api/auth/account            delete the caller's own account

Routes stay thin: the rules live in :mod:`app.services.auth_service`.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cookies import REFRESH_COOKIE_NAME, clear_auth_cookies, set_auth_cookies
from app.database.rls import RLSContextError, stamp_service_context
from app.database.session import get_db
from app.middleware.jwt_auth import get_current_user_claims
from app.schemas.auth import (
    AccountExportResponse,
    CaptchaConfigResponse,
    DeleteAccountRequest,
    DeleteAccountResponse,
    EmailChangeRequest,
    EmailChangeVerifyRequest,
    EmailCodeRequest,
    IdentityMembership,
    IdentityOrganization,
    IdentityResponse,
    IdentityUser,
    LoginRequest,
    MessageResponse,
    RefreshTokenRequest,
    SessionInfo,
    SessionResponse,
    UpdateProfileRequest,
    UserProfile,
    VerifyLoginOtpRequest,
)
from app.services.identity_service import IdentityAccountDisabledError
from app.services import (
    IdentityService,
    account_service,
    auth_service,
    turnstile,
    user_service,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def _stamp_identity_bootstrap(session: AsyncSession) -> None:
    """Pre-tenant identity paths run in reason-logged service context.

    Sign-in code request/verify, dev-login and identity provisioning read
    and create users/organizations before any tenant can be pinned. A
    stamp failure is HTTP 503, never an unstamped identity write.
    """
    try:
        await stamp_service_context(session, reason="identity_bootstrap")
    except RLSContextError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in is temporarily unavailable. Please try again shortly.",
        ) from exc


log = logging.getLogger("app.auth.identity")


# ── Passwordless sign-in ──────────────────────────────────────────────────


@router.post("/email-code/request", response_model=MessageResponse)
async def email_code_request(
    payload: EmailCodeRequest, session: AsyncSession = Depends(get_db)
):
    """Email a one-time sign-in code. Creates the account when the address is new."""
    await turnstile.verify_turnstile(payload.turnstile_token)
    await _stamp_identity_bootstrap(session)
    try:
        await auth_service.request_email_code(session, payload)
    except auth_service.EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in codes cannot be sent right now. Please try again shortly.",
        ) from exc
    return MessageResponse(
        message="If this address can receive sign-in codes, a code is on its way."
    )


@router.get("/legal")
async def legal_versions():
    """The signup document versions currently in force, for the sign-up form.

    ``approved`` is false while any document is still a draft. Production refuses
    to create accounts until it is true.
    """
    from app.core.config import settings

    return {
        "terms_version": settings.legal_terms_version,
        "privacy_version": settings.legal_privacy_version,
        "marketing_version": settings.legal_marketing_version,
        "approved": settings.legal_versions_approved,
    }


@router.get("/captcha-config", response_model=CaptchaConfigResponse)
async def captcha_config():
    """Whether the Turnstile captcha widget should be shown, and its site key.

    Enabled only when both Turnstile keys are configured; the secret key is
    never returned.
    """
    return CaptchaConfigResponse(**turnstile.captcha_config())


@router.post("/email-code/verify", response_model=SessionResponse)
async def email_code_verify(
    payload: VerifyLoginOtpRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
):
    """Exchange the emailed code for an httpOnly session cookie."""
    await _stamp_identity_bootstrap(session)
    tokens = await auth_service.verify_email_code(
        session, payload, user_agent=request.headers.get("user-agent")
    )
    set_auth_cookies(
        response, access_token=tokens.access_token, refresh_token=tokens.refresh_token
    )
    return SessionResponse(token_type=tokens.token_type, expires_in=tokens.expires_in)


@router.post("/dev-login", response_model=SessionResponse)
async def dev_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
):
    """Development-only password sign-in. Returns 404 unless explicitly enabled."""
    await _stamp_identity_bootstrap(session)
    tokens = await auth_service.dev_password_login(
        session, payload, user_agent=request.headers.get("user-agent")
    )
    set_auth_cookies(
        response, access_token=tokens.access_token, refresh_token=tokens.refresh_token
    )
    return SessionResponse(token_type=tokens.token_type, expires_in=tokens.expires_in)


# ── Session management ────────────────────────────────────────────────────


@router.post("/refresh", response_model=SessionResponse)
async def refresh(
    request: Request, response: Response, payload: Optional[RefreshTokenRequest] = None
):
    """Rotate the session. Accepts the refresh token in the body or the cookie."""
    token = (payload.refresh_token if payload else None) or request.cookies.get(
        REFRESH_COOKIE_NAME
    )
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh token."
        )
    tokens = await auth_service.refresh_tokens(
        RefreshTokenRequest(refresh_token=token),
        user_agent=request.headers.get("user-agent"),
    )
    set_auth_cookies(
        response, access_token=tokens.access_token, refresh_token=tokens.refresh_token
    )
    return SessionResponse(token_type=tokens.token_type, expires_in=tokens.expires_in)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request, response: Response, payload: Optional[RefreshTokenRequest] = None
):
    """End this session and clear the session cookies."""
    token = (payload.refresh_token if payload else None) or request.cookies.get(
        REFRESH_COOKIE_NAME
    )
    auth_service.logout(token)
    clear_auth_cookies(response)
    return MessageResponse(message="Logged out.")


@router.post("/logout-all", response_model=MessageResponse)
async def logout_all(
    response: Response, claims: dict = Depends(get_current_user_claims)
):
    """Revoke every session for the caller, signing out every device."""
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    auth_service.logout_all(user_id)
    clear_auth_cookies(response)
    return MessageResponse(message="Signed out of all devices.")


@router.get("/sessions", response_model=list[SessionInfo])
async def list_sessions(
    request: Request, claims: dict = Depends(get_current_user_claims)
):
    """List the caller's live sessions, newest first.

    ``current`` marks the session whose refresh cookie came with this
    request; bearer-only callers get no current marker.
    """
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    sessions = auth_service.list_sessions(
        user_id, request.cookies.get(REFRESH_COOKIE_NAME)
    )
    return [SessionInfo(**session) for session in sessions]


@router.delete("/sessions/{session_id}", response_model=MessageResponse)
async def revoke_session(
    session_id: str,
    request: Request,
    response: Response,
    claims: dict = Depends(get_current_user_claims),
):
    """Revoke one of the caller's sessions by id.

    Revoking the current session also clears the session cookies. Unknown
    and other users' session ids both return 404.
    """
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    was_current = auth_service.revoke_session(
        user_id, session_id, request.cookies.get(REFRESH_COOKIE_NAME)
    )
    if was_current:
        clear_auth_cookies(response)
    return MessageResponse(message="Session revoked.")


# ── Email change ──────────────────────────────────────────────────────────


@router.post("/email-change/request", response_model=MessageResponse)
async def email_change_request(
    payload: EmailChangeRequest,
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
):
    """Email a confirmation code to the requested new address."""
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    await turnstile.verify_turnstile(payload.turnstile_token)
    await _stamp_identity_bootstrap(session)
    try:
        await auth_service.request_email_change(
            session, auth_subject=user_id, new_email=payload.new_email
        )
    except auth_service.EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Confirmation codes cannot be sent right now. Please try again shortly.",
        ) from exc
    # The same response whether or not the address can be used, so the
    # endpoint cannot be used to check which addresses have accounts.
    return MessageResponse(
        message=(
            "If that address can be used for this account, "
            "a confirmation code is on its way to it."
        )
    )


@router.post("/email-change/verify", response_model=MessageResponse)
async def email_change_verify(
    payload: EmailChangeVerifyRequest,
    response: Response,
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
):
    """Confirm the new email address and sign out every device.

    All sessions are revoked, including this one, so the session cookies
    are cleared and the next sign-in uses the new address.
    """
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    await _stamp_identity_bootstrap(session)
    await auth_service.verify_email_change(
        session, auth_subject=user_id, code=payload.code
    )
    clear_auth_cookies(response)
    return MessageResponse(
        message="Email address updated. Please sign in again with your new email address."
    )


# ── Profile ───────────────────────────────────────────────────────────────


@router.get("/me", response_model=UserProfile)
async def me(
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
):
    """Return the signed-in user's profile."""
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )

    await _stamp_identity_bootstrap(session)
    profile = await user_service.get_user_profile(session, user_id)
    if profile:
        return profile
    # No stored profile: say so. Never fabricate one from token claims —
    # an invented "active" status/plan/role could mask a deleted or
    # disabled account and mislead every client reading this endpoint.
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="User profile not found. Please sign in again.",
    )


@router.patch("/profile", response_model=UserProfile)
async def update_profile(
    payload: UpdateProfileRequest,
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
):
    """Update the signed-in user's display name."""
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    await _stamp_identity_bootstrap(session)
    profile = await user_service.update_profile(
        session, user_id, full_name=payload.full_name
    )
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found."
        )
    return profile


# ── Identity provisioning ─────────────────────────────────────────────────


@router.get("/identity", response_model=IdentityResponse)
async def identity(
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
) -> IdentityResponse:
    """Create or read the caller's user, personal organization and default project.

    Idempotent: the first call provisions the records in one transaction, and
    later calls return the existing ones.
    """
    sub = claims.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )

    email = claims.get("email")
    full_name = claims.get("name") or None
    given_name = claims.get("given_name") or None
    avatar_url = claims.get("picture") or None
    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account has no email address.",
        )

    log.info("identity_resolve sub=%s", sub)

    await _stamp_identity_bootstrap(session)
    svc = IdentityService(session)
    try:
        result = await svc.upsert_identity(
            auth_subject=sub,
            email=email,
            full_name=full_name,
            given_name=given_name,
            avatar_url=avatar_url,
        )
        await session.commit()

        user, org, member = result.user, result.organization, result.membership
        return IdentityResponse(
            user=IdentityUser(
                id=str(user.id),
                auth_subject=user.auth_subject,
                email=user.email,
                full_name=user.full_name,
                avatar_url=user.avatar_url,
                role=user.role.value,
                platform_role=user.role.value,
                status=user.status.value,
                created_at=user.created_at,
                last_login_at=user.last_login_at,
            ),
            organization=IdentityOrganization(
                id=str(org.id),
                name=org.name,
                slug=org.slug,
                plan=org.plan.value,
                owner_user_id=str(org.owner_user_id),
                created_at=org.created_at,
            ),
            membership=IdentityMembership(
                id=str(member.id),
                organization_id=str(member.organization_id),
                user_id=str(member.user_id),
                role=member.role.value,
                status=member.status.value,
                joined_at=member.joined_at,
            ),
            is_new_user=result.is_new_user,
        )
    except IdentityAccountDisabledError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        ) from exc
    except ValueError as exc:
        # Never echo the exception: identity errors can carry database
        # detail (constraint names, addresses) that is not the caller's.
        await session.rollback()
        log.warning("identity_conflict sub=%s reason=%s", sub, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your workspace could not be prepared. Please try again shortly.",
        ) from exc
    except Exception as exc:  # noqa: BLE001 - never invent a workspace on failure
        await session.rollback()
        log.warning(
            "identity_unavailable sub=%s reason=%s",
            sub,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Workspace is temporarily unavailable. Please try again shortly.",
        ) from exc


# ── Account data export and deletion ──────────────────────────────────────


def _account_error(exc: Exception) -> HTTPException:
    """Map account-service refusals to honest HTTP statuses."""
    if isinstance(exc, account_service.AccountNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, account_service.AccountInactiveError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, account_service.ConfirmationMismatchError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/account/export", response_model=AccountExportResponse)
async def account_export(
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
):
    """Export the signed-in caller's own account data as JSON.

    The payload states its own scope and exclusions; secrets and other
    members' personal data are never included.
    """
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    await _stamp_identity_bootstrap(session)
    try:
        return await account_service.export_account(session, user_id)
    except (
        account_service.AccountNotFoundError,
        account_service.AccountInactiveError,
    ) as exc:
        raise _account_error(exc) from exc


@router.delete("/account", response_model=DeleteAccountResponse)
async def account_delete(
    payload: DeleteAccountRequest,
    response: Response,
    claims: dict = Depends(get_current_user_claims),
    session: AsyncSession = Depends(get_db),
):
    """Delete the signed-in caller's own account.

    Requires re-typing the account email plus the word ``DELETE``. Refused
    while the caller owns a workspace with other active members, or is the
    only active platform super-admin. On success every session is revoked
    and the session cookies are cleared.
    """
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims."
        )
    await _stamp_identity_bootstrap(session)
    try:
        result = await account_service.delete_account(
            session, user_id, confirm_email=payload.confirm_email
        )
    except (
        account_service.AccountNotFoundError,
        account_service.AccountInactiveError,
        account_service.ConfirmationMismatchError,
        account_service.AccountDeletionBlockedError,
    ) as exc:
        await session.rollback()
        raise _account_error(exc) from exc
    auth_service.logout_all(user_id)
    clear_auth_cookies(response)
    return result
