"""Authentication service: token issue, refresh and sessions."""

from __future__ import annotations

from fastapi import (
    HTTPException,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models.user import User
from app.database.repositories.user_repository import UserRepository
from app.schemas.auth import (
    RefreshTokenRequest,
    TokensResponse,
)
from app.services import token_service
from app.database.rls import service_session

from app.services.auth_service.common import (
    log,
    _to_tokens_response,
)


def _issue_tokens(user: User, *, user_agent: str | None = None) -> TokensResponse:
    """Issue a token pair for ``user``; the subject is their auth subject."""
    try:
        pair = token_service.issue_token_pair(
            user_id=user.auth_subject,
            email=user.email,
            name=user.full_name,
            user_agent=user_agent,
        )
    except Exception as exc:  # noqa: BLE001 - never leak internals to the client
        log.error(
            "token_issue_failed user=%s err=%s", user.auth_subject, type(exc).__name__
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in is temporarily unavailable. Please try again shortly.",
        )
    return _to_tokens_response(pair)


async def refresh_tokens(
    data: RefreshTokenRequest,
    session: AsyncSession | None = None,
    *,
    user_agent: str | None = None,
) -> TokensResponse:
    """Rotate a refresh token and return a new token pair.

    The account must still be active: a disabled user's sessions are
    revoked (refresh tokens and already-issued access tokens alike) and
    rotation is refused, so disabling an account cuts access at once.
    ``session`` is injectable for tests; otherwise a short-lived session is
    opened for the status check. If the account store cannot be reached the
    refresh fails closed (503) without consuming the presented token.
    """
    refresh_token = data.refresh_token
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired. Please sign in again.",
        )
    try:
        user_id = token_service.peek_user_id(refresh_token)
    except Exception as exc:  # noqa: BLE001 - the token store is unreachable
        log.error("token_refresh_failed err=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session refresh is temporarily unavailable. Please try again shortly.",
        )
    if user_id is not None:
        try:
            active = await _account_is_active(user_id, session)
        except Exception as exc:  # noqa: BLE001 - fail closed on store errors
            log.error("token_refresh_status_failed err=%s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Session refresh is temporarily unavailable. Please try again shortly.",
            )
        if not active:
            logout_all(user_id)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account has been disabled.",
            )
    try:
        pair = token_service.rotate(refresh_token, user_agent=user_agent)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired. Please sign in again.",
        )
    except Exception as exc:  # noqa: BLE001 - the token store is unreachable
        log.error("token_refresh_failed err=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session refresh is temporarily unavailable. Please try again shortly.",
        )
    return _to_tokens_response(pair)


async def _account_is_active(auth_subject: str, session: AsyncSession | None) -> bool:
    """True only when the account exists and its status is ``active``."""
    if session is not None:
        user = await UserRepository(session).get_by_auth_subject(auth_subject)
        return user is not None and user.status.value == "active"
    from app.database.session import AsyncSessionLocal, init_engine

    init_engine()
    if AsyncSessionLocal is None:  # pragma: no cover - init_engine sets it
        raise RuntimeError("database session factory unavailable")
    async with service_session(
        AsyncSessionLocal, reason="identity_account_check"
    ) as own_session:
        user = await UserRepository(own_session).get_by_auth_subject(auth_subject)
        return user is not None and user.status.value == "active"


def logout(refresh_token: str | None) -> None:
    """Revoke the presented refresh token. Logout always succeeds for the caller."""
    if refresh_token:
        try:
            token_service.revoke(refresh_token)
        except Exception:  # noqa: BLE001 - best effort
            pass


def logout_all(user_id: str) -> None:
    """Revoke every session for ``user_id`` on every device, access tokens included."""
    try:
        token_service.revoke_all_for_user(user_id)
    except Exception:  # noqa: BLE001 - best effort
        pass


_SESSIONS_UNAVAILABLE = (
    "Your sessions cannot be loaded right now. Please try again shortly."
)


def list_sessions(user_id: str, current_refresh_token: str | None) -> list[dict]:
    """The caller's live sessions, marking the one this request came from.

    ``current`` is only claimed when the presented refresh token belongs to
    that session; a bearer-only caller (no refresh cookie) gets no current
    marker rather than a guess. Fails with 503 when the token store is
    unreachable — an empty list would falsely claim no other sessions exist.
    """
    try:
        current_family_id = (
            token_service.peek_family_id(current_refresh_token)
            if current_refresh_token
            else None
        )
        return token_service.list_sessions(user_id, current_family_id=current_family_id)
    except Exception as exc:  # noqa: BLE001 - degrade honestly, never invent
        log.error("session_list_failed err=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_SESSIONS_UNAVAILABLE,
        ) from exc


def revoke_session(
    user_id: str, session_id: str, current_refresh_token: str | None
) -> bool:
    """Revoke one of the caller's sessions. Returns True if it was current.

    Unknown and other users' session ids are indistinguishable (404), so
    the endpoint cannot be used to probe session ids.
    """
    try:
        current_family_id = (
            token_service.peek_family_id(current_refresh_token)
            if current_refresh_token
            else None
        )
        revoked = token_service.revoke_session(user_id, session_id)
    except Exception as exc:  # noqa: BLE001 - degrade honestly
        log.error("session_revoke_failed err=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_SESSIONS_UNAVAILABLE,
        ) from exc
    if not revoked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Session not found."
        )
    log.info(
        "session_revoked user=%s current=%s", user_id, session_id == current_family_id
    )
    return session_id == current_family_id
