from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.contact import ContactSubmission, NewsletterSubscriber
from app.database.rls import RLSContextError, stamp_service_context


class ContactIn(BaseModel):
    name: str
    email: EmailStr
    company: Optional[str] = None
    message: str
    type: Optional[str] = "contact"  # contact | demo | sales
    # Cloudflare Turnstile token. Required only when Turnstile is configured
    # (see GET /api/auth/captcha-config); ignored otherwise.
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)


class NewsletterIn(BaseModel):
    email: EmailStr


def register_contact_routes(api, get_db) -> None:
    """``get_db`` is the FastAPI dependency callable (app.database.session.get_db)."""
    from fastapi import BackgroundTasks, Depends, HTTPException, status

    from app.services import notifications, turnstile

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

    @api.post("/newsletter")
    async def subscribe_newsletter(
        payload: NewsletterIn, session: AsyncSession = Depends(get_db)
    ):
        email = payload.email.lower()
        # newsletter_subscribers is service-only under RLS stage 3 prep
        # (the upsert needs UPDATE on conflict, which cannot be public).
        try:
            await stamp_service_context(session, reason="public_newsletter_subscribe")
        except RLSContextError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not subscribe. Please retry.",
            ) from None
        stmt = (
            pg_insert(NewsletterSubscriber)
            .values(email=email)
            .on_conflict_do_update(
                index_elements=["email"],
                set_={"updated_at": datetime.now(timezone.utc)},
            )
        )
        await session.execute(stmt)
        await session.commit()
        return {"message": "Subscribed successfully"}
