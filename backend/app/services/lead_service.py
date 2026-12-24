"""Lead service — scoring heuristics + capture helpers.

Capture is deduped by the database, not just by a look-up: one live lead
per conversation and one open lead per widget visitor session without a
conversation (partial unique indexes, migration 0084). A repeat
submission that loses a simultaneous race enriches the winning row in
place and reports ``created=False``, so callers notify only once.

Shared by the dashboard ``/api/leads`` router and the public widget lead
endpoint so a captured contact always produces a first-class ``leads`` row
with a sensible score/temperature.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.lead import Lead, LeadStatus, LeadTemperature
from app.database.models.webhook import WebhookEventType
from app.services import webhook_outbox, workflow_triggers


# Intent keywords that signal buying interest → boost the score.
# English plus the ways Indian customers actually ask: Tenglish/Hinglish
# transliteration and Telugu/Hindi script. Phrases stay specific so a
# casual "kavali" (want) alone does not read as ready to buy.
_HOT_KEYWORDS = (
    "quote",
    "quotation",
    "pricing",
    "price",
    "buy",
    "purchase",
    "demo",
    "trial",
    "book",
    "appointment",
    "schedule",
    "contract",
    "invoice",
    "subscribe",
    "upgrade",
    "enterprise",
    "sales",
    "talk to",
    # Tenglish / Hinglish buying intent.
    "rate entha",
    "entha avuthundi",
    "booking cheyali",
    "book cheyali",
    "appointment kavali",
    "konali",
    "order cheyali",
    "kitna hoga",
    "kitna padega",
    "book karna",
    "booking karna",
    "appointment chahiye",
    "order karna",
    "kharidna",
    # Telugu / Hindi script buying intent.
    "ధర ఎంత",
    "బుకింగ్",
    "అపాయింట్‌మెంట్ కావాలి",
    "కొనాలి",
    "कीमत कितनी",
    "बुकिंग",
    "अपॉइंटमेंट चाहिए",
    "खरीदना",
)
_WARM_KEYWORDS = (
    "interested",
    "info",
    "information",
    "details",
    "learn",
    "how much",
    "compare",
    "feature",
    "support",
    "help",
    # Tenglish / Hinglish interest.
    "kavali",
    "entha",
    "details cheppandi",
    "chahiye",
    "kitna",
    "batao",
    # Telugu / Hindi script interest.
    "కావాలి",
    "ఎంత",
    "विवरण",
    "चाहिए",
    "कितना",
)


def score_lead(
    *,
    email: Optional[str],
    phone: Optional[str],
    company: Optional[str],
    intent: Optional[str],
    message: Optional[str],
) -> tuple[int, LeadTemperature]:
    """Deterministic 0-100 lead score + temperature.

    Completeness of contact details + buying-intent keywords drive the score.
    A reachable contact (phone or email) plus clear buying intent is hot:
    for a local business the phone number is the sale, so phone-only
    enquiries must not sit in the warm queue for a day.
    """
    score = 0
    if email:
        score += 30
    if phone:
        score += 30
    if company:
        score += 15

    blob = " ".join(filter(None, [intent or "", message or ""])).lower()
    if any(k in blob for k in _HOT_KEYWORDS):
        score += 40
    elif any(k in blob for k in _WARM_KEYWORDS):
        score += 12

    score = max(0, min(100, score))

    if score >= 70:
        temp = LeadTemperature.hot
    elif score >= 40:
        temp = LeadTemperature.warm
    else:
        temp = LeadTemperature.cold
    return score, temp


def _build_lead(
    *,
    organization_id: uuid.UUID,
    project_id: Optional[uuid.UUID] = None,
    conversation_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    widget_id: Optional[uuid.UUID] = None,
    widget_session_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    company: Optional[str] = None,
    intent: Optional[str] = None,
    message: Optional[str] = None,
    source: str = "widget",
    status: Optional[LeadStatus] = None,
    score: Optional[int] = None,
    temperature: Optional[LeadTemperature] = None,
) -> Lead:
    if score is None or temperature is None:
        auto_score, auto_temp = score_lead(
            email=email, phone=phone, company=company, intent=intent, message=message
        )
        score = auto_score if score is None else score
        temperature = auto_temp if temperature is None else temperature
    extra = (
        {"widget_session_id": str(widget_session_id)}
        if widget_session_id is not None and conversation_id is None
        else {}
    )
    return Lead(
        organization_id=organization_id,
        project_id=project_id,
        conversation_id=conversation_id,
        agent_id=agent_id,
        widget_id=widget_id,
        widget_session_id=(widget_session_id if conversation_id is None else None),
        name=(name or None),
        email=(email or None),
        phone=(phone or None),
        company=(company or None),
        intent=(intent or None),
        message=(message or None),
        source=source,
        status=status or LeadStatus.new,
        score=score,
        temperature=temperature,
        extra=extra,
    )


def _enqueue_lead_generated(session: AsyncSession, lead: Lead) -> None:
    """Queue ``lead.generated`` in the caller's transaction.

    Fires only for a genuinely new lead row (``create_lead`` and the
    winning insert in ``_insert_or_winner``); enriching an existing lead
    never re-fires, and a lost dedupe race fires only on the winner.
    Bulk contact imports deliberately do not fire per row — see
    ``lead_import_service.save_valid_rows``. The payload carries ids,
    source and status only: no name, email, phone or message text.
    """
    webhook_outbox.enqueue(
        session,
        organization_id=lead.organization_id,
        event=WebhookEventType.LEAD_GENERATED,
        data={
            "lead_id": str(lead.id) if lead.id is not None else None,
            "conversation_id": (
                str(lead.conversation_id) if lead.conversation_id is not None else None
            ),
            "source": lead.source,
            "status": lead.status.value if lead.status is not None else None,
        },
    )


async def create_lead(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: Optional[uuid.UUID] = None,
    conversation_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    widget_id: Optional[uuid.UUID] = None,
    widget_session_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    company: Optional[str] = None,
    intent: Optional[str] = None,
    message: Optional[str] = None,
    source: str = "widget",
    status: Optional[LeadStatus] = None,
    score: Optional[int] = None,
    temperature: Optional[LeadTemperature] = None,
) -> Lead:
    """Create + flush a Lead, auto-scoring when score is not supplied."""
    lead = _build_lead(
        organization_id=organization_id,
        project_id=project_id,
        conversation_id=conversation_id,
        agent_id=agent_id,
        widget_id=widget_id,
        widget_session_id=widget_session_id,
        name=name,
        email=email,
        phone=phone,
        company=company,
        intent=intent,
        message=message,
        source=source,
        status=status,
        score=score,
        temperature=temperature,
    )
    session.add(lead)
    await session.flush()
    _enqueue_lead_generated(session, lead)
    await workflow_triggers.fire_lead_created(session, lead)
    return lead


def _merge_into(
    existing: Lead,
    *,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    company: Optional[str] = None,
    intent: Optional[str] = None,
    message: Optional[str] = None,
    source: Optional[str] = None,
    status: Optional[LeadStatus] = None,
    widget_session_id: Optional[uuid.UUID] = None,
) -> None:
    """Fold a repeat submission into the existing lead, in place.

    Known values are never blanked out; the score only ever moves up as
    the visitor reveals more intent.
    """
    if name and not existing.name:
        existing.name = name
    if email and not existing.email:
        existing.email = email
    if phone and not existing.phone:
        existing.phone = phone
    if company and not existing.company:
        existing.company = company
    if intent and not existing.intent:
        existing.intent = intent
    if message and not existing.message:
        existing.message = message
    # A lead-form submission is a stronger signal than a passive chat.
    if source == "widget" and existing.source != "widget":
        existing.source = source
    if widget_session_id is not None and existing.conversation_id is None:
        existing.widget_session_id = widget_session_id
        existing.extra = {
            **(existing.extra or {}),
            "widget_session_id": str(widget_session_id),
        }
    new_score, new_temp = score_lead(
        email=existing.email,
        phone=existing.phone,
        company=existing.company,
        intent=existing.intent,
        message=message or existing.message,
    )
    if new_score >= (existing.score or 0):
        existing.score = new_score
        existing.temperature = new_temp
    if status is not None:
        existing.status = status


async def _conversation_lead(
    session: AsyncSession,
    organization_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> Optional[Lead]:
    return await session.scalar(
        select(Lead)
        .where(Lead.organization_id == organization_id)
        .where(Lead.conversation_id == conversation_id)
        .where(Lead.deleted_at.is_(None))
        .order_by(Lead.created_at.desc())
        .limit(1)
    )


async def _open_session_lead(
    session: AsyncSession,
    organization_id: uuid.UUID,
    widget_session_id: uuid.UUID,
) -> Optional[Lead]:
    """The open lead this visitor session already captured, if any.

    A won/lost lead is closed history: a new submission is a new
    enquiry, so only open leads dedupe.
    """
    return await session.scalar(
        select(Lead)
        .where(Lead.organization_id == organization_id)
        .where(Lead.widget_session_id == widget_session_id)
        .where(Lead.conversation_id.is_(None))
        .where(Lead.deleted_at.is_(None))
        .where(Lead.status.notin_([LeadStatus.won, LeadStatus.lost]))
        .order_by(Lead.created_at.desc())
        .limit(1)
    )


async def _insert_or_winner(session: AsyncSession, lead: Lead, find_winner):
    """Insert ``lead``; on a dedupe race return the winning row instead.

    Returns ``(lead, created)``. The savepoint keeps a lost race from
    aborting the caller's transaction, and the workflow trigger fires
    only for a genuinely new lead.
    """
    try:
        async with session.begin_nested():
            session.add(lead)
            await session.flush()
    except IntegrityError:
        winner = await find_winner()
        if winner is None:
            raise
        return winner, False
    _enqueue_lead_generated(session, lead)
    await workflow_triggers.fire_lead_created(session, lead)
    return lead, True


async def _enrich_or_winner(
    session: AsyncSession, existing: Lead, find_winner, **merge_kwargs
):
    """Enrich ``existing``; if stamping it loses a race, enrich the winner.

    Stamping a legacy lead with the visitor session can collide with an
    open lead a simultaneous submission just created for that session.
    The savepoint rolls the stamp back and the winner is enriched
    instead, so exactly one open lead remains.
    """
    try:
        # Merge inside the savepoint so a rollback also undoes the
        # in-memory stamp; otherwise the next flush would retry it.
        async with session.begin_nested():
            _merge_into(existing, **merge_kwargs)
            await session.flush()
    except IntegrityError:
        winner = await find_winner()
        if winner is None or winner is existing:
            raise
        _merge_into(winner, **merge_kwargs)
        await session.flush()
        return winner
    return existing


async def upsert_conversation_lead(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    conversation_id: Optional[uuid.UUID],
    project_id: Optional[uuid.UUID] = None,
    agent_id: Optional[uuid.UUID] = None,
    widget_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    company: Optional[str] = None,
    intent: Optional[str] = None,
    message: Optional[str] = None,
    source: str = "chat",
    status: Optional[LeadStatus] = None,
) -> Lead:
    """Create-or-update the single lead attached to a conversation.

    Every visitor who chats (even one "just checking" with no contact details)
    becomes a first-class lead, and their thread is the lead's source of truth.
    Deduped on ``conversation_id`` — by look-up, and by the database when
    two captures race — so a later lead-form submission enriches the same
    lead instead of creating a duplicate.
    """
    merge: dict[str, Any] = dict(
        name=name,
        email=email,
        phone=phone,
        company=company,
        intent=intent,
        message=message,
        source=source,
        status=status,
    )
    if conversation_id is not None:
        existing = await _conversation_lead(session, organization_id, conversation_id)
        if existing is not None:
            _merge_into(existing, **merge)
            await session.flush()
            return existing

        async def find_winner():
            return await _conversation_lead(session, organization_id, conversation_id)

        lead, created = await _insert_or_winner(
            session,
            _build_lead(
                organization_id=organization_id,
                project_id=project_id,
                conversation_id=conversation_id,
                agent_id=agent_id,
                widget_id=widget_id,
                name=name,
                email=email,
                phone=phone,
                company=company,
                intent=intent,
                message=message,
                source=source,
                status=status,
            ),
            find_winner,
        )
        if not created:
            _merge_into(lead, **merge)
            await session.flush()
        return lead
    return await create_lead(
        session,
        organization_id=organization_id,
        project_id=project_id,
        conversation_id=None,
        agent_id=agent_id,
        widget_id=widget_id,
        name=name,
        email=email,
        phone=phone,
        company=company,
        intent=intent,
        message=message,
        source=source,
        status=status,
    )


async def capture_widget_lead(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    project_id: Optional[uuid.UUID],
    conversation_id: Optional[uuid.UUID],
    widget_id: uuid.UUID,
    widget_session_id: uuid.UUID,
    agent_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    company: Optional[str] = None,
    message: Optional[str] = None,
    normalize_phone=None,
) -> tuple[Lead, bool]:
    """Capture one widget lead-form submission. Returns ``(lead, created)``.

    With a conversation the lead dedupes on it. Without one (the visitor
    submitted the form before ever chatting) it dedupes on the visitor
    session. Both are enforced by partial unique indexes, so simultaneous
    repeat submissions produce one lead, enriched in place, and only the
    creator reports ``created=True`` (the caller notifies only then).

    Leads captured before the session stamp existed are matched on
    widget + submitted contact details and stamped on enrich; that legacy
    match is a look-up, and if a simultaneous submission wins the stamp
    race the winning row is enriched instead.
    """
    merge: dict[str, Any] = dict(
        name=name,
        email=email,
        phone=phone,
        company=company,
        message=message,
        source="widget",
    )
    if conversation_id is not None:
        existing = await _conversation_lead(session, organization_id, conversation_id)
        if existing is not None:
            _merge_into(existing, **merge)
            await session.flush()
            return existing, False

        async def find_conversation_winner():
            return await _conversation_lead(session, organization_id, conversation_id)

        lead, created = await _insert_or_winner(
            session,
            _build_lead(
                organization_id=organization_id,
                project_id=project_id,
                conversation_id=conversation_id,
                agent_id=agent_id,
                widget_id=widget_id,
                name=name,
                email=email,
                phone=phone,
                company=company,
                message=message,
                source="widget",
            ),
            find_conversation_winner,
        )
        if not created:
            _merge_into(lead, **merge)
            await session.flush()
        return lead, created

    async def find_session_winner():
        return await _open_session_lead(session, organization_id, widget_session_id)

    existing = await find_session_winner()
    if existing is None:
        # Pre-stamp rows: the session id lived only in ``extra``.
        existing = await session.scalar(
            select(Lead)
            .where(Lead.organization_id == organization_id)
            .where(Lead.widget_id == widget_id)
            .where(Lead.conversation_id.is_(None))
            .where(Lead.deleted_at.is_(None))
            .where(Lead.status.notin_([LeadStatus.won, LeadStatus.lost]))
            .where(Lead.extra["widget_session_id"].astext == str(widget_session_id))
            .order_by(Lead.created_at.desc())
            .limit(1)
        )
    if existing is None:
        contact = []
        if email:
            contact.append(func.lower(Lead.email) == email.strip().lower())
        if phone:
            phones = {phone.strip()}
            if normalize_phone is not None:
                phones.add(normalize_phone(phone))
            contact.append(Lead.phone.in_([p for p in phones if p]))
        if contact:
            existing = await session.scalar(
                select(Lead)
                .where(Lead.organization_id == organization_id)
                .where(Lead.widget_id == widget_id)
                .where(Lead.conversation_id.is_(None))
                .where(Lead.source == "widget")
                .where(Lead.deleted_at.is_(None))
                .where(Lead.status.notin_([LeadStatus.won, LeadStatus.lost]))
                .where(or_(*contact))
                .order_by(Lead.created_at.desc())
                .limit(1)
            )
    if existing is not None:
        lead = await _enrich_or_winner(
            session,
            existing,
            find_session_winner,
            widget_session_id=widget_session_id,
            **merge,
        )
        return lead, False

    lead, created = await _insert_or_winner(
        session,
        _build_lead(
            organization_id=organization_id,
            project_id=project_id,
            conversation_id=None,
            agent_id=agent_id,
            widget_id=widget_id,
            widget_session_id=widget_session_id,
            name=name,
            email=email,
            phone=phone,
            company=company,
            message=message,
            source="widget",
        ),
        find_session_winner,
    )
    if not created:
        _merge_into(lead, widget_session_id=widget_session_id, **merge)
        await session.flush()
    return lead, created
