"""Lead service — scoring heuristics + capture helpers.

Capture is deduped by the database, not just by a look-up: one live lead
per conversation and one open lead per widget visitor session without a
conversation (partial unique indexes, migration 0084). A repeat
submission that loses a simultaneous race enriches the winning row in
place and reports ``created=False``, so callers notify only once.

Capture is also deduped by person: one open lead per organization +
normalized phone number. Every surface (voice, chat, widget, manual,
import) merges into that lead instead of creating a second one, so a
caller who already exists as a consented imported lead never spawns a
duplicate cold lead with the consent record stranded on the other row.
A per-phone advisory lock serialises the look-up + insert on
PostgreSQL, so simultaneous captures of the same number converge on
one lead. A won/lost lead is closed history: a new enquiry starts a
fresh lead, but the consent/opt-out record carries over to it.

Shared by the dashboard ``/api/leads`` router and the public widget lead
endpoint so a captured contact always produces a first-class ``leads`` row
with a sensible score/temperature.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, or_, select, text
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


# ─────────────────────── phone identity + consent ───────────────────────


def normalize_phone_key(phone: Optional[str]) -> Optional[str]:
    """Canonical matching key for a phone number, or None when unusable.

    Digits only, with the forms the same person arrives in unified:
    ``+91 98765 43210``, ``0091…``, trunk ``09876543210`` and the bare
    national ``9876543210`` (Indian mobile, as CSV imports store it)
    all key to ``919876543210`` — the form a voice provider reports.
    Other international numbers key to their full digit string. A bare
    10-digit number not starting 6-9 is left as-is rather than guessed
    to be Indian.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", str(phone))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]  # national trunk prefix
    if len(digits) == 10 and digits[0] in "6789":
        digits = f"91{digits}"  # Indian mobile without country code
    if not 7 <= len(digits) <= 15:
        return None
    return digits


def phone_digit_variants(key: str) -> set[str]:
    """Digit strings a stored phone may reduce to for this key.

    Exactly the pre-images of :func:`normalize_phone_key`, so a stored
    row whose digits are in this set always canonicalizes back to
    ``key`` (verified again in Python before any merge).
    """
    variants = {key, f"00{key}"}
    if len(key) == 12 and key.startswith("91"):
        variants.add(key[2:])  # national form
        variants.add(f"0{key[2:]}")  # trunk form
    return variants


def _dialect_name(session: AsyncSession) -> Optional[str]:
    bind = getattr(session, "bind", None)
    name = getattr(getattr(bind, "dialect", None), "name", None)
    return name if isinstance(name, str) else None


async def lock_phone_key(
    session: AsyncSession, organization_id: uuid.UUID, key: str
) -> None:
    """Serialise capture of one phone number within the transaction.

    PostgreSQL advisory lock, released at commit/rollback like the
    lead-import lock: two simultaneous captures (or a capture racing
    an import commit) for the same organization + number cannot both
    miss the look-up and insert duplicates. Off PostgreSQL there is
    no advisory lock and no concurrent writer to exclude.
    """
    if _dialect_name(session) != "postgresql":
        return
    lock_key = int.from_bytes(
        hashlib.sha256(f"lead-phone:{organization_id}:{key}".encode()).digest()[:8],
        "big",
        signed=True,
    )
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})


async def find_lead_for_phone(
    session: AsyncSession,
    organization_id: uuid.UUID,
    phone: Optional[str],
    *,
    open_only: bool = True,
) -> Optional[Lead]:
    """The lead this organization already holds for a phone number.

    Open leads dedupe capture, oldest first (the canonical row merges
    attach to). With ``open_only=False`` the most recent lead of any
    status is returned, for consent carry-over. Matching is on the
    normalized key, so stored formatting never splits one person.
    """
    key = normalize_phone_key(phone)
    if key is None:
        return None
    variants = sorted(phone_digit_variants(key))
    stmt = (
        select(Lead)
        .where(Lead.organization_id == organization_id)
        .where(Lead.deleted_at.is_(None))
        .where(Lead.phone.is_not(None))
    )
    if open_only:
        stmt = stmt.where(Lead.status.notin_([LeadStatus.won, LeadStatus.lost]))
    if _dialect_name(session) == "postgresql":
        stmt = stmt.where(func.regexp_replace(Lead.phone, r"\D", "", "g").in_(variants))
    else:
        stored = variants + [f"+{variant}" for variant in variants]
        stmt = stmt.where(Lead.phone.in_(stored))
    if open_only:
        stmt = stmt.order_by(Lead.created_at.asc(), Lead.id.asc())
    else:
        stmt = stmt.order_by(Lead.created_at.desc(), Lead.id.desc())
    candidate = await session.scalar(stmt.limit(1))
    if candidate is None or normalize_phone_key(candidate.phone) != key:
        return None
    return candidate


#: Consent provenance recorded in ``lead.extra`` (set by lead import).
_CONSENT_KEYS = (
    "consent",
    "consent_source",
    "consent_recorded_at",
    "consent_note",
)
#: Safety flags that must never be lost when leads merge or restart.
_CONSENT_FLAGS = ("opted_out", "suppressed")


def consent_extra_from(extra: Optional[dict[str, Any]]) -> dict[str, Any]:
    """The consent record worth carrying to another lead row, if any."""
    if not extra:
        return {}
    carried: dict[str, Any] = {}
    if str(extra.get("consent") or "").lower() in ("granted", "denied"):
        for name in _CONSENT_KEYS:
            if name in extra:
                carried[name] = extra[name]
    for flag in _CONSENT_FLAGS:
        if extra.get(flag):
            carried[flag] = True
    return carried


def preserve_consent(target: Lead, source_extra: Optional[dict[str, Any]]) -> None:
    """Fold a consent record into ``target`` without ever weakening it.

    A granted/denied record fills in only where the target has none
    (unknown/absent); an existing decision is never overwritten by a
    merge. Opt-out/suppression flags always carry across.
    """
    carried = consent_extra_from(source_extra)
    if not carried:
        return
    extra = dict(target.extra or {})
    changed = False
    if str(extra.get("consent") or "unknown").lower() not in (
        "granted",
        "denied",
    ):
        for name in _CONSENT_KEYS:
            if name in carried:
                extra[name] = carried[name]
                changed = True
    for flag in _CONSENT_FLAGS:
        if carried.get(flag) and not extra.get(flag):
            extra[flag] = True
            changed = True
    if changed:
        target.extra = extra


async def _consent_carryover_extra(
    session: AsyncSession, organization_id: uuid.UUID, phone: Optional[str]
) -> dict[str, Any]:
    """Consent record from a previous (closed) lead for this number."""
    previous = await find_lead_for_phone(
        session, organization_id, phone, open_only=False
    )
    if previous is None:
        return {}
    return consent_extra_from(previous.extra)


def _attach_conversation(
    lead: Lead,
    conversation_id: Optional[uuid.UUID],
    *,
    source: Optional[str] = None,
) -> None:
    """Attach a conversation to the surviving lead.

    A lead with no conversation yet (an imported contact) adopts it.
    A lead already attached to an earlier conversation keeps that
    link — it is the thread of record — and records the latest one
    in ``extra`` instead of stealing the unique conversation slot.
    """
    if conversation_id is None:
        return
    extra = dict(lead.extra or {})
    if lead.conversation_id is None:
        lead.conversation_id = conversation_id
    elif lead.conversation_id != conversation_id:
        extra["last_conversation_id"] = str(conversation_id)
    if source:
        extra["last_source"] = source
    if extra != (lead.extra or {}):
        lead.extra = extra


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
    extra: Optional[dict[str, Any]] = None,
) -> Lead:
    if score is None or temperature is None:
        auto_score, auto_temp = score_lead(
            email=email, phone=phone, company=company, intent=intent, message=message
        )
        score = auto_score if score is None else score
        temperature = auto_temp if temperature is None else temperature
    merged_extra = dict(extra or {})
    if widget_session_id is not None and conversation_id is None:
        merged_extra["widget_session_id"] = str(widget_session_id)
    extra = merged_extra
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
    """Create + flush a Lead, auto-scoring when score is not supplied.

    Deduped by organization + normalized phone: when an open lead for
    the number already exists it is enriched and returned instead of
    creating a duplicate (no ``lead.generated`` re-fire). When only a
    closed lead exists, the new lead inherits its consent record.
    """
    key = normalize_phone_key(phone)
    if key is not None:
        await lock_phone_key(session, organization_id, key)
        existing = await find_lead_for_phone(session, organization_id, phone)
        if existing is not None:
            _merge_into(
                existing,
                name=name,
                email=email,
                phone=phone,
                company=company,
                intent=intent,
                message=message,
                source=source,
                status=status,
                widget_session_id=widget_session_id,
            )
            if score is not None and score > (existing.score or 0):
                existing.score = score
                if temperature is not None:
                    existing.temperature = temperature
            _attach_conversation(existing, conversation_id, source=source)
            await session.flush()
            return existing
    extra = (
        await _consent_carryover_extra(session, organization_id, phone)
        if key is not None
        else {}
    )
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
        extra=extra,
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
    # A lead-form submission is a stronger signal than a passive chat,
    # but it never rewrites where the lead originally came from: an
    # imported or manually created lead keeps that origin (its consent
    # provenance hangs off it), with the latest surface in ``extra``.
    if source == "widget" and existing.source not in (
        "widget",
        "import",
        "manual",
    ):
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


_OPEN_STATUS_RANK = {
    LeadStatus.new: 0,
    LeadStatus.contacted: 1,
    LeadStatus.qualified: 2,
}


async def _fold_duplicate_into(
    session: AsyncSession,
    canonical: Lead,
    duplicate: Lead,
    *,
    conversation_id: Optional[uuid.UUID],
    source: Optional[str],
    merge: dict[str, Any],
) -> Lead:
    """Merge a duplicate open lead into the canonical phone lead.

    Happens when a conversation/session lead was created before the
    person's phone number was known and the number turns out to belong
    to an existing lead: contact details, pipeline progress, assignee
    and the consent record fold into the canonical row, the duplicate
    is soft-deleted (freeing its conversation/session unique slots),
    and the conversation attaches to the survivor. Exactly one open
    lead for the number remains.
    """
    _merge_into(
        canonical,
        name=duplicate.name,
        email=duplicate.email,
        phone=duplicate.phone,
        company=duplicate.company,
        intent=duplicate.intent,
        message=duplicate.message,
    )
    _merge_into(canonical, **merge)
    preserve_consent(canonical, duplicate.extra)
    if canonical.assigned_to is None:
        canonical.assigned_to = duplicate.assigned_to
    if (duplicate.score or 0) > (canonical.score or 0):
        canonical.score = duplicate.score
        canonical.temperature = duplicate.temperature
    if merge.get("status") is None and _OPEN_STATUS_RANK.get(
        duplicate.status, -1
    ) > _OPEN_STATUS_RANK.get(canonical.status, -1):
        canonical.status = duplicate.status
    duplicate.deleted_at = datetime.now(timezone.utc)
    # Flush the soft-delete before attaching the conversation, so the
    # one-live-lead-per-conversation index never sees both rows.
    await session.flush()
    _attach_conversation(canonical, conversation_id, source=source)
    await session.flush()
    return canonical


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

    Deduped on the person too: when the phone number already belongs
    to an open lead in this organization (an imported consented
    contact, say) the conversation attaches to that lead instead of
    spawning a second cold one, and its consent record is preserved.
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
        key = normalize_phone_key(phone)
        if key is not None:
            await lock_phone_key(session, organization_id, key)
        existing = await _conversation_lead(session, organization_id, conversation_id)
        phone_lead = (
            await find_lead_for_phone(session, organization_id, phone)
            if key is not None
            else None
        )
        if (
            existing is not None
            and phone_lead is not None
            and phone_lead is not existing
            and existing.status not in (LeadStatus.won, LeadStatus.lost)
        ):
            return await _fold_duplicate_into(
                session,
                phone_lead,
                existing,
                conversation_id=conversation_id,
                source=source,
                merge=merge,
            )
        if existing is not None:
            _merge_into(existing, **merge)
            if phone_lead is not None and phone_lead is not existing:
                preserve_consent(existing, phone_lead.extra)
            await session.flush()
            return existing
        if phone_lead is not None:
            _merge_into(phone_lead, **merge)
            _attach_conversation(phone_lead, conversation_id, source=source)
            await session.flush()
            return phone_lead

        async def find_winner():
            return await _conversation_lead(session, organization_id, conversation_id)

        extra = (
            await _consent_carryover_extra(session, organization_id, phone)
            if key is not None
            else {}
        )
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
                extra=extra,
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

    The person dedupes too: a submitted phone number that already
    belongs to an open lead in this organization merges into that
    lead (consent preserved) instead of creating a duplicate.
    """
    merge: dict[str, Any] = dict(
        name=name,
        email=email,
        phone=phone,
        company=company,
        message=message,
        source="widget",
    )
    key = normalize_phone_key(phone)
    if key is not None:
        await lock_phone_key(session, organization_id, key)
    phone_lead = (
        await find_lead_for_phone(session, organization_id, phone)
        if key is not None
        else None
    )
    if conversation_id is not None:
        existing = await _conversation_lead(session, organization_id, conversation_id)
        if (
            existing is not None
            and phone_lead is not None
            and phone_lead is not existing
            and existing.status not in (LeadStatus.won, LeadStatus.lost)
        ):
            lead = await _fold_duplicate_into(
                session,
                phone_lead,
                existing,
                conversation_id=conversation_id,
                source="widget",
                merge=merge,
            )
            return lead, False
        if existing is not None:
            _merge_into(existing, **merge)
            if phone_lead is not None and phone_lead is not existing:
                preserve_consent(existing, phone_lead.extra)
            await session.flush()
            return existing, False
        if phone_lead is not None:
            _merge_into(phone_lead, **merge)
            _attach_conversation(phone_lead, conversation_id, source="widget")
            await session.flush()
            return phone_lead, False

        async def find_conversation_winner():
            return await _conversation_lead(session, organization_id, conversation_id)

        extra = (
            await _consent_carryover_extra(session, organization_id, phone)
            if key is not None
            else {}
        )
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
                extra=extra,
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
    if phone_lead is not None:
        if existing is not None and existing is not phone_lead:
            lead = await _fold_duplicate_into(
                session,
                phone_lead,
                existing,
                conversation_id=None,
                source="widget",
                merge=merge,
            )
            _merge_into(lead, widget_session_id=widget_session_id)
            await session.flush()
            return lead, False
        lead = await _enrich_or_winner(
            session,
            phone_lead,
            find_session_winner,
            widget_session_id=widget_session_id,
            **merge,
        )
        if lead is not phone_lead:
            # Lost the session-stamp race: the winning session lead is
            # enriched instead, with the phone lead's consent record.
            preserve_consent(lead, phone_lead.extra)
            await session.flush()
        return lead, False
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

    extra = (
        await _consent_carryover_extra(session, organization_id, phone)
        if key is not None
        else {}
    )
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
            extra=extra,
        ),
        find_session_winner,
    )
    if not created:
        _merge_into(lead, widget_session_id=widget_session_id, **merge)
        await session.flush()
    return lead, created
