"""Legal document versions and recorded signup consent for the console.

The Legal & Privacy page links the live public pages; this module adds
the version stamps behind them and the aggregate record of what people
accepted at signup. Every figure comes from ``signup_consents`` rows
written in the same transaction that creates the account (one row per
document per account, enforced by a unique constraint), so a record
count is also an account count for that document. Only aggregates
leave the server: no names, emails or per-account rows.

Honest limits, stated in the response as well as here:

- Accounts created before consent recording began have no rows, so the
  counts cover recorded signups only, never every account.
- A version starting with ``draft`` (or an empty version) is not
  approved; production refuses to create accounts until all three
  signup documents carry an approved version. The console reports
  that state, it cannot approve a version.
- The cookie policy has no version stamp and no consent state is
  recorded for cookies: the site sets essential cookies only, so
  there is no cookie choice to report. Marketing consent below is
  the optional signup choice, not a cookie choice.
- This is a record of acceptance, not an approval history of the
  legal text itself; text changes still go through release review.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.database.models.signup_consent import SIGNUP_DOCUMENTS, SignupConsent

_DOCUMENT_LABELS = {
    "terms": "Terms of Service",
    "privacy": "Privacy Policy",
    "marketing": "Marketing emails",
}

_DOCUMENT_PATHS = {
    "terms": "/terms",
    "privacy": "/privacy",
    "marketing": None,
}


def _current_version(document: str) -> str:
    return {
        "terms": settings.legal_terms_version,
        "privacy": settings.legal_privacy_version,
        "marketing": settings.legal_marketing_version,
    }[document]


def _version_approved(version: str) -> bool:
    """Same rule as ``Settings.legal_versions_approved``, per document."""
    return bool(version) and not version.lower().startswith("draft")


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    # Consent times are written in UTC; a naive value from a driver that
    # drops the offset is still UTC, never local time.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


async def legal_overview(
    session: AsyncSession, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Current legal versions plus recorded signup consent, aggregated.

    One grouped query over ``signup_consents`` (document, version,
    granted) with first/last recorded times, plus one distinct-account
    count. The caller is responsible for platform-admin authorisation
    and audit logging; row-level security admits the read through the
    service context stamped after that check.
    """
    rows = (
        await session.execute(
            select(
                SignupConsent.document,
                SignupConsent.version,
                SignupConsent.granted,
                func.count(SignupConsent.id),
                func.min(SignupConsent.recorded_at),
                func.max(SignupConsent.recorded_at),
            ).group_by(
                SignupConsent.document,
                SignupConsent.version,
                SignupConsent.granted,
            )
        )
    ).all()
    accounts_with_records = int(
        await session.scalar(select(func.count(func.distinct(SignupConsent.user_id))))
        or 0
    )

    # document -> version -> aggregate, folded in Python so the shape is
    # identical whatever order the database returns groups in.
    by_document: dict[str, dict[str, dict[str, Any]]] = {
        document: {} for document in SIGNUP_DOCUMENTS
    }
    for document, version, granted, count, first_at, last_at in rows:
        versions = by_document.setdefault(document, {})
        entry = versions.setdefault(
            version,
            {
                "version": version,
                "granted": 0,
                "declined": 0,
                "first_recorded_at": None,
                "last_recorded_at": None,
            },
        )
        entry["granted" if granted else "declined"] += int(count)
        if first_at is not None and (
            entry["first_recorded_at"] is None or first_at < entry["first_recorded_at"]
        ):
            entry["first_recorded_at"] = first_at
        if last_at is not None and (
            entry["last_recorded_at"] is None or last_at > entry["last_recorded_at"]
        ):
            entry["last_recorded_at"] = last_at

    documents = []
    for document in SIGNUP_DOCUMENTS:
        current_version = _current_version(document)
        version_rows: list[dict[str, Any]] = sorted(
            by_document.get(document, {}).values(),
            key=lambda entry: (
                entry["last_recorded_at"] is not None,
                entry["last_recorded_at"],
                entry["version"],
            ),
            reverse=True,
        )
        granted = sum(entry["granted"] for entry in version_rows)
        declined = sum(entry["declined"] for entry in version_rows)
        on_current = sum(
            entry["granted"] + entry["declined"]
            for entry in version_rows
            if entry["version"] == current_version
        )
        documents.append(
            {
                "document": document,
                "label": _DOCUMENT_LABELS[document],
                "path": _DOCUMENT_PATHS[document],
                "current_version": current_version,
                "current_version_approved": _version_approved(current_version),
                "required_at_signup": document != "marketing",
                "recorded_accounts": granted + declined,
                "granted": granted,
                "declined": declined,
                "on_current_version": on_current,
                "on_older_versions": granted + declined - on_current,
                "versions": [
                    {
                        "version": entry["version"],
                        "is_current": entry["version"] == current_version,
                        "granted": entry["granted"],
                        "declined": entry["declined"],
                        "first_recorded_at": _iso(entry["first_recorded_at"]),
                        "last_recorded_at": _iso(entry["last_recorded_at"]),
                    }
                    for entry in version_rows
                ],
            }
        )

    generated_at = now or datetime.now(timezone.utc)
    return {
        "generated_at": generated_at.isoformat(),
        "versions_approved": settings.legal_versions_approved,
        "accounts_with_consent_records": accounts_with_records,
        "documents": documents,
        "notes": [
            "Counts cover recorded signups only: accounts created before "
            "consent recording began have no consent rows.",
            "A version starting with draft is not approved; production "
            "refuses to create accounts until every signup document "
            "carries an approved version.",
            "No cookie consent state is recorded: the site sets essential "
            "cookies only, so there is no cookie choice to report. "
            "Marketing consent is the optional signup choice.",
            "This reports recorded acceptance, not an approval history "
            "of the legal text; text changes go through release review.",
        ],
    }


class LegalUnavailable(RuntimeError):
    """The consent store could not be read.

    Raised instead of answering "not found" or an empty document when
    the read itself failed, so an unreadable store is never mistaken
    for a document with no recorded consent.
    """


def _percent(part: int, whole: int) -> Optional[float]:
    if whole <= 0:
        return None
    return round(part * 100.0 / whole, 1)


async def legal_document_detail(
    session: AsyncSession,
    document: str,
    *,
    now: Optional[datetime] = None,
    months: int = 12,
) -> Optional[dict[str, Any]]:
    """One signup document in detail: versions, trend, completeness.

    Returns ``None`` for a document that is not a signup document
    (the caller answers 404) and raises :class:`LegalUnavailable`
    when the consent store cannot be read. Aggregates only, exactly
    like the overview: no account identities leave the server.

    The monthly trend buckets recorded answers by UTC calendar month
    over the trailing ``months`` months including the current partial
    month; records older than the window are counted separately so
    the trend never silently drops them. Completeness compares this
    document against every account that has any consent record, so an
    account whose record set is partial is visible as a count, never
    named.
    """
    if document not in SIGNUP_DOCUMENTS:
        return None
    generated_at = now or datetime.now(timezone.utc)
    if generated_at.tzinfo is None:
        generated_at = generated_at.replace(tzinfo=timezone.utc)
    generated_at = generated_at.astimezone(timezone.utc)

    # First day of the earliest month in the trailing window.
    month_index = generated_at.year * 12 + (generated_at.month - 1) - (months - 1)
    window_start = datetime(
        month_index // 12, month_index % 12 + 1, 1, tzinfo=timezone.utc
    )

    try:
        version_rows = (
            await session.execute(
                select(
                    SignupConsent.version,
                    SignupConsent.granted,
                    func.count(SignupConsent.id),
                    func.min(SignupConsent.recorded_at),
                    func.max(SignupConsent.recorded_at),
                )
                .where(SignupConsent.document == document)
                .group_by(SignupConsent.version, SignupConsent.granted)
            )
        ).all()
        trend_rows = (
            await session.execute(
                select(SignupConsent.granted, SignupConsent.recorded_at).where(
                    SignupConsent.document == document
                )
            )
        ).all()
        accounts_with_any = int(
            await session.scalar(
                select(func.count(func.distinct(SignupConsent.user_id)))
            )
            or 0
        )
    except SQLAlchemyError as exc:
        raise LegalUnavailable("signup consent records could not be read") from exc

    current_version = _current_version(document)
    by_version: dict[str, dict[str, Any]] = {}
    for version, granted, count, first_at, last_at in version_rows:
        entry = by_version.setdefault(
            version,
            {
                "version": version,
                "granted": 0,
                "declined": 0,
                "first_recorded_at": None,
                "last_recorded_at": None,
            },
        )
        entry["granted" if granted else "declined"] += int(count)
        if first_at is not None and (
            entry["first_recorded_at"] is None or first_at < entry["first_recorded_at"]
        ):
            entry["first_recorded_at"] = first_at
        if last_at is not None and (
            entry["last_recorded_at"] is None or last_at > entry["last_recorded_at"]
        ):
            entry["last_recorded_at"] = last_at

    granted_total = sum(entry["granted"] for entry in by_version.values())
    declined_total = sum(entry["declined"] for entry in by_version.values())
    recorded_accounts = granted_total + declined_total
    on_current = sum(
        entry["granted"] + entry["declined"]
        for entry in by_version.values()
        if entry["version"] == current_version
    )

    versions = [
        {
            "version": entry["version"],
            "is_current": entry["version"] == current_version,
            "version_approved": _version_approved(entry["version"]),
            "granted": entry["granted"],
            "declined": entry["declined"],
            "recorded_accounts": entry["granted"] + entry["declined"],
            "share_of_recorded_percent": _percent(
                entry["granted"] + entry["declined"], recorded_accounts
            ),
            "first_recorded_at": _iso(entry["first_recorded_at"]),
            "last_recorded_at": _iso(entry["last_recorded_at"]),
        }
        for entry in sorted(
            by_version.values(),
            key=lambda entry: (
                entry["last_recorded_at"] is not None,
                entry["last_recorded_at"],
                entry["version"],
            ),
            reverse=True,
        )
    ]

    monthly: list[dict[str, Any]] = []
    for offset in range(months):
        index = month_index + offset
        monthly.append(
            {
                "month": f"{index // 12:04d}-{index % 12 + 1:02d}",
                "granted": 0,
                "declined": 0,
                "recorded_accounts": 0,
                "is_current_month": offset == months - 1,
            }
        )
    by_month = {entry["month"]: entry for entry in monthly}
    before_window = 0
    for granted, recorded_at in trend_rows:
        if recorded_at is None:
            continue
        moment = recorded_at
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc)
        if moment < window_start:
            before_window += 1
            continue
        month_entry = by_month.get(f"{moment.year:04d}-{moment.month:02d}")
        if month_entry is None:
            continue
        month_entry["granted" if granted else "declined"] += 1
        month_entry["recorded_accounts"] += 1

    return {
        "generated_at": generated_at.isoformat(),
        "document": document,
        "label": _DOCUMENT_LABELS[document],
        "path": _DOCUMENT_PATHS[document],
        "current_version": current_version,
        "current_version_approved": _version_approved(current_version),
        "required_at_signup": document != "marketing",
        "recorded_accounts": recorded_accounts,
        "granted": granted_total,
        "declined": declined_total,
        "granted_percent": _percent(granted_total, recorded_accounts),
        "on_current_version": on_current,
        "on_older_versions": recorded_accounts - on_current,
        "on_current_version_percent": _percent(on_current, recorded_accounts),
        "versions": versions,
        "monthly": monthly,
        "monthly_window_months": months,
        "recorded_before_window": before_window,
        "accounts_with_any_consent_record": accounts_with_any,
        "accounts_with_records_missing_this_document": max(
            accounts_with_any - recorded_accounts, 0
        ),
        "notes": [
            "Counts cover recorded signups only: accounts created before "
            "consent recording began have no consent rows and are not "
            "counted here or in the completeness figures.",
            "Monthly figures bucket each recorded answer by the UTC "
            "calendar month it was recorded in; the current month is "
            "partial, and answers recorded before the window are "
            "counted separately rather than dropped.",
            "An account counted as missing this document has a consent "
            "record for another signup document but none for this one; "
            "the console reports the count only, never the accounts.",
            "This reports recorded acceptance, not an approval history "
            "of the legal text; text changes go through release review.",
        ],
    }
