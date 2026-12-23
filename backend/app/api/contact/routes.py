from typing import Optional

from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.contact import ContactSubmission
from app.database.rls import RLSContextError, stamp_service_context


class ContactIn(BaseModel):
    # Caps match the contact_submissions columns; message is bounded
    # free text. Oversized public input is a 422, not a database error.
    name: str = Field(max_length=160)
    email: EmailStr
    company: Optional[str] = Field(default=None, max_length=160)
    message: str = Field(max_length=4000)
    type: Optional[str] = Field(default="contact", max_length=20)
    # Cloudflare Turnstile token. Required only when Turnstile is configured
    # (see GET /api/auth/captcha-config); ignored otherwise.
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)


class NewsletterIn(BaseModel):
    email: EmailStr
    # Cloudflare Turnstile token, same contract as the contact form:
    # required only when Turnstile is configured (see
    # GET /api/auth/captcha-config). With no secret configured the captcha
    # is explicitly off — the request is not presented as captcha-verified;
    # once a secret is configured, verification fails closed.
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)


class NewsletterTokenIn(BaseModel):
    # Confirmation/unsubscribe token from the emailed link.
    token: str = Field(max_length=512)


def register_contact_routes(api, get_db) -> None:
    """``get_db`` is the FastAPI dependency callable (app.database.session.get_db)."""
    from fastapi import BackgroundTasks, Depends, HTTPException, Query, status

    from fastapi.responses import JSONResponse

    from app.services import newsletter, notifications, turnstile

    @api.post("/contact")
    async def submit_contact(
        payload: ContactIn,
        background_tasks: BackgroundTasks,
        session: AsyncSession = Depends(get_db),
    ):
        await turnstile.verify_turnstile(payload.turnstile_token)
        # contact_submissions is service-only under RLS stage 3 prep;
        # stamp after validation, fail closed.
        try:
            await stamp_service_context(session, reason="public_contact_submission")
        except RLSContextError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not accept the submission. Please retry.",
            ) from None
        row = ContactSubmission(
            name=payload.name,
            email=payload.email,
            company=payload.company,
            message=payload.message,
            type=payload.type or "contact",
        )
        session.add(row)
        await session.commit()
        # Notify the support inbox after the commit, off the response path.
        # Without SUPPORT_NOTIFICATION_EMAIL or a mail provider this logs a
        # no-op; the stored submission is the record either way.
        background_tasks.add_task(
            notifications.notify_contact_submission,
            submission_id=row.id,
            name=row.name,
            email=row.email,
            company=row.company,
            message=row.message,
            type_=row.type,
        )
        return {"message": "Thanks! We'll be in touch shortly.", "id": str(row.id)}

    async def _stamp_newsletter_context(session: AsyncSession, reason: str) -> None:
        # newsletter_subscribers is service-only under RLS stage 3 prep;
        # stamp after validation, fail closed.
        try:
            await stamp_service_context(session, reason=reason)
        except RLSContextError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not complete the request. Please retry.",
            ) from None

    def _token_response(body: dict) -> JSONResponse:
        # Token links must not be cached or leaked via Referer.
        return JSONResponse(
            content=body,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    @api.post("/newsletter", status_code=status.HTTP_202_ACCEPTED)
    async def subscribe_newsletter(
        payload: NewsletterIn, session: AsyncSession = Depends(get_db)
    ):
        # Same captcha contract as the contact form: off (and not claimed
        # as verified) until a Turnstile secret is configured, then fail
        # closed — a refused captcha stores and emails nothing.
        await turnstile.verify_turnstile(payload.turnstile_token)
        await _stamp_newsletter_context(session, "public_newsletter_subscribe")
        # Double opt-in: this only records a pending subscription and
        # emails a confirmation link; the address is not subscribed until
        # the link is opened. See app/services/newsletter.py.
        return await newsletter.request_subscription(session, payload.email.lower())

    @api.get("/newsletter/confirm")
    async def confirm_newsletter_get(
        token: str = Query(max_length=512), session: AsyncSession = Depends(get_db)
    ):
        await _stamp_newsletter_context(session, "public_newsletter_confirm")
        return _token_response(await newsletter.confirm_subscription(session, token))

    @api.post("/newsletter/confirm")
    async def confirm_newsletter_post(
        payload: NewsletterTokenIn, session: AsyncSession = Depends(get_db)
    ):
        await _stamp_newsletter_context(session, "public_newsletter_confirm")
        return _token_response(
            await newsletter.confirm_subscription(session, payload.token)
        )

    @api.get("/newsletter/unsubscribe")
    async def unsubscribe_newsletter_get(
        token: str = Query(max_length=512), session: AsyncSession = Depends(get_db)
    ):
        await _stamp_newsletter_context(session, "public_newsletter_unsubscribe")
        return _token_response(await newsletter.unsubscribe(session, token))

    @api.post("/newsletter/unsubscribe")
    async def unsubscribe_newsletter_post(
        payload: NewsletterTokenIn, session: AsyncSession = Depends(get_db)
    ):
        await _stamp_newsletter_context(session, "public_newsletter_unsubscribe")
        return _token_response(await newsletter.unsubscribe(session, payload.token))
