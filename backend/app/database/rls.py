"""PostgreSQL row-level-security (RLS) context plumbing — stage 0.

Tenant isolation today is enforced by application queries
(``organization_id`` filters). This module is the database-level seam that
lets PostgreSQL policies enforce the same boundary once the application
connects as the non-owner ``oraone_app`` role created by migration
``0078_rls_stage01``. See ``docs/security/ROW-LEVEL-SECURITY.md`` for the
staged plan, the audit findings behind it, and the cutover checklist.

Three flaws in the original session stamp are fixed here:

1. **Non-fatal failure.** The stamp used to log a warning and continue, so
   a request could run with no tenant pinned. Stamping now fails closed:
   :class:`RLSContextError` propagates and the caller must refuse the
   request (the org dependency turns it into HTTP 503).
2. **Transaction-local vs. commits.** ``set_config(..., true)`` dies at
   COMMIT, and route handlers commit mid-request all over the codebase,
   silently dropping the tenant pin for every later query in the same
   request. The context is now also stored in ``session.info`` and an
   ``after_begin`` listener re-stamps it at the start of every new
   transaction on that session, so commits no longer lose it.
3. **No explicit cross-tenant path.** Platform-admin and (later) worker /
   public-widget code that legitimately reads across tenants now stamps an
   explicit ``app.bypass_rls = 'on'`` service context instead of simply
   leaving the session unstamped, which policies treat as "no tenant"
   (zero rows) rather than "all tenants".

Stamping is skipped only when the session is bound to a known
non-PostgreSQL dialect (unit tests on SQLite), where ``set_config`` does
not exist and no policy can apply. On PostgreSQL — and on sessions whose
dialect cannot be determined — a failed stamp always raises.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

log = logging.getLogger("app.rls")

#: ``session.info`` key holding the active :class:`RLSContext`.
SESSION_INFO_KEY = "oraone_rls_context"

ORG_SETTING = "app.org_id"
USER_SETTING = "app.user_id"
BYPASS_SETTING = "app.bypass_rls"

_SET_CONFIG = text("SELECT set_config(:k, :v, true)")


class RLSContextError(RuntimeError):
    """The tenant context could not be stamped on the DB session.

    Callers must fail closed (refuse the request / abort the job): running
    tenant queries without a pinned context is exactly what RLS exists to
    prevent once policies are enforced for the application role.
    """


@dataclass(frozen=True)
class RLSContext:
    """Tenant context pinned to a database session.

    Exactly one of three shapes is valid:

    - tenant context: ``organization_id`` set, ``service_bypass`` false;
    - user-only context: ``user_id`` set, no organization, no bypass —
      identity/profile paths before a tenant is chosen; stage-2 policies
      admit the pinned user's own identity rows and nothing tenant-scoped;
    - service context: ``service_bypass`` true, no organization — only for
      code paths that are authorised to read across tenants (platform
      admin today; workers and public-widget resolution at cutover).
    """

    organization_id: Optional[uuid.UUID] = None
    user_id: Optional[uuid.UUID] = None
    service_bypass: bool = False

    def __post_init__(self) -> None:
        if self.service_bypass and self.organization_id is not None:
            raise ValueError(
                "RLSContext cannot pin an organization and bypass RLS at once."
            )
        if (
            not self.service_bypass
            and self.organization_id is None
            and self.user_id is None
        ):
            raise ValueError(
                "RLSContext needs an organization_id or user_id unless "
                "service_bypass is explicitly set."
            )

    def settings(self) -> tuple[tuple[str, str], ...]:
        """All three GUCs, always — so a re-stamp clears any stale value."""
        return (
            (ORG_SETTING, str(self.organization_id) if self.organization_id else ""),
            (USER_SETTING, str(self.user_id) if self.user_id else ""),
            (BYPASS_SETTING, "on" if self.service_bypass else "off"),
        )


def _dialect_name(session: Any) -> Optional[str]:
    """Best-effort dialect of a session's bind; ``None`` if unknown."""
    bind = getattr(session, "bind", None)
    dialect = getattr(bind, "dialect", None)
    name = getattr(dialect, "name", None)
    return name if isinstance(name, str) else None


def _store(session: Any, context: Optional[RLSContext]) -> None:
    info = getattr(session, "info", None)
    if isinstance(info, dict):
        if context is None:
            info.pop(SESSION_INFO_KEY, None)
        else:
            info[SESSION_INFO_KEY] = context


async def stamp_rls_context(session: AsyncSession, context: RLSContext) -> None:
    """Pin ``context`` to ``session`` for this and every later transaction.

    Raises :class:`RLSContextError` if the stamp cannot be applied on a
    PostgreSQL (or unknown-dialect) session. Never logs-and-continues.
    """
    dialect = _dialect_name(session)
    if dialect is not None and dialect != "postgresql":
        # SQLite test sessions etc.: set_config does not exist and no RLS
        # policy can apply. Still record the context so behaviour is
        # observable and consistent if the session is later inspected.
        _store(session, context)
        return
    try:
        for key, value in context.settings():
            await session.execute(_SET_CONFIG.bindparams(k=key, v=value))
    except Exception as exc:
        raise RLSContextError(
            "Could not stamp the tenant context on the database session; "
            "refusing to run tenant queries without it."
        ) from exc
    _store(session, context)


async def stamp_org_context(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: Optional[uuid.UUID] = None,
) -> None:
    """Pin a single tenant (the normal authenticated-request path)."""
    await stamp_rls_context(
        session, RLSContext(organization_id=organization_id, user_id=user_id)
    )


async def stamp_service_context(
    session: AsyncSession,
    *,
    user_id: Optional[uuid.UUID] = None,
    reason: str,
) -> None:
    """Pin an explicit cross-tenant service context.

    ``reason`` is required so every bypass is greppable and reviewable; it
    is logged (without identifiers) each time the context is stamped.
    """
    log.info("rls_service_context reason=%s", reason)
    await stamp_rls_context(session, RLSContext(user_id=user_id, service_bypass=True))


async def stamp_user_context(session: AsyncSession, *, user_id: uuid.UUID) -> None:
    """Pin only the user (pre-tenant identity/profile paths)."""
    await stamp_rls_context(session, RLSContext(user_id=user_id))


@asynccontextmanager
async def scoped_rls_context(
    session: AsyncSession, context: RLSContext, *, reason: str = ""
) -> AsyncIterator[None]:
    """Stamp ``context`` for the block, then restore the previous context.

    For paths that run inside an already-stamped request but briefly need
    a different context (catalogue seeding, feature-flag resolution,
    invite preview): a bare re-stamp would leave the rest of the request
    in the new context — service bypass leaking past the block is worse
    than no stamp at all. Restores (or clears, if there was none) in
    ``finally``; a restore failure raises :class:`RLSContextError`.
    """
    info = getattr(session, "info", None)
    previous = info.get(SESSION_INFO_KEY) if isinstance(info, dict) else None
    if context.service_bypass:
        log.info("rls_service_context reason=%s", reason or "scoped")
    await stamp_rls_context(session, context)
    try:
        yield
    finally:
        if previous is None:
            await clear_rls_context(session)
        else:
            await stamp_rls_context(session, previous)


@asynccontextmanager
async def service_session(
    maker: Callable[[], Any] | None, *, reason: str
) -> AsyncIterator[AsyncSession]:
    """Open a background session already stamped with service context.

    Workers claim/sweep across tenants, so their sessions must never run
    unstamped (zero rows at cutover) nor silently bypass: the reason is
    logged and greppable. Callers that resolve a single tenant should
    re-stamp that organization before tenant work (see notifications and
    the webhook outbox delivery path). A stamp failure raises
    :class:`RLSContextError` and the job must abort, not continue.
    """
    if maker is None:
        raise RLSContextError(
            "Database session factory is not initialised; refusing to run "
            "background work without a stamped session."
        )
    async with maker() as session:
        await stamp_service_context(session, reason=reason)
        yield session


async def clear_rls_context(session: AsyncSession) -> None:
    """Drop any pinned context (session reuse across tenants/jobs)."""
    _store(session, None)
    dialect = _dialect_name(session)
    if dialect is not None and dialect != "postgresql":
        return
    try:
        for key in (ORG_SETTING, USER_SETTING, BYPASS_SETTING):
            await session.execute(_SET_CONFIG.bindparams(k=key, v=""))
    except Exception as exc:
        raise RLSContextError(
            "Could not clear the tenant context on the database session."
        ) from exc


def _restamp_on_begin(session: Session, _transaction: Any, connection: Any) -> None:
    """``after_begin`` listener: re-pin the context after every COMMIT.

    ``set_config(..., true)`` is transaction-local, so without this the
    first mid-request ``commit()`` would silently unpin the tenant. The
    listener runs on the synchronous session/connection facade that
    SQLAlchemy's async layer drives, which is the documented seam for
    per-transaction ``SET`` statements.
    """
    context = session.info.get(SESSION_INFO_KEY)
    if context is None:
        return
    dialect = getattr(getattr(connection, "dialect", None), "name", None)
    if dialect != "postgresql":
        return
    for key, value in context.settings():
        connection.execute(_SET_CONFIG, {"k": key, "v": value})


_installed = False


def install_rls_listeners() -> None:
    """Register the re-stamp listener once (idempotent)."""
    global _installed
    if _installed:
        return
    event.listen(Session, "after_begin", _restamp_on_begin)
    _installed = True


install_rls_listeners()
