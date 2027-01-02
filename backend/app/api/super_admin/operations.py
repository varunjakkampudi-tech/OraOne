"""Super Admin conversations, audit logs, billing, usage, security, infrastructure and releases endpoints (split from routes.py)."""

from __future__ import annotations

from datetime import datetime
from typing import (
    Any,
    Optional,
)
from uuid import UUID
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.super_admin.deps import (
    PlatformAdminContext,
    get_platform_admin,
    require_backup_recording_token,
)
from app.api.super_admin.helpers import _audit
from app.database.session import get_db
from app.services import platform_admin as svc

router = APIRouter(prefix="/api/super-admin", tags=["super-admin"])


@router.get("/conversations")
async def get_conversations(
    q: Optional[str] = None,
    channel: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.conversations(db, q=q, channel=channel, limit=limit)


@router.get("/audit-logs")
async def get_audit_logs(
    q: Optional[str] = None,
    action: Optional[str] = None,
    resource: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.audit_logs(db, q=q, action=action, resource=resource, limit=limit)


@router.get("/billing")
async def get_billing(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.billing(db)


@router.get("/invoices")
async def get_invoices(
    q: Optional[str] = Query(default=None, max_length=200),
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(paid|open|void)$",
        description="Narrow the records to one invoice status.",
    ),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Invoice records that already exist, newest first.

    Read-only: free beta issues no invoices, so an empty list is the
    expected state. Nothing here creates, charges, voids or sends an
    invoice, and no payment provider is called. Provider identifiers
    and hosted invoice URLs are not exposed. The audit record carries
    the filter shape only, never the search text.
    """
    _audit(
        admin,
        "read",
        "platform_invoices",
        status=status_filter,
        limit=limit,
        offset=offset,
        searched=bool(q and q.strip()),
    )
    return await svc.list_invoices(
        db, q=q, status_filter=status_filter, limit=limit, offset=offset
    )


@router.get("/invoices/export.csv")
async def get_invoices_export(
    q: Optional[str] = Query(default=None, max_length=200),
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(paid|open|void)$",
        description="Narrow the export to one invoice status.",
    ),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """CSV export of matching invoice records, capped server-side.

    The cap and whether this file was cut short are stated in the
    ``X-Invoice-Export-Truncated`` header and audit-logged with the
    row count; the search text itself is never audit-logged.
    """
    csv_text, row_count, truncated = await svc.export_invoices_csv(
        db, q=q, status_filter=status_filter
    )
    _audit(
        admin,
        "export",
        "platform_invoices",
        status=status_filter,
        rows=row_count,
        truncated=truncated,
        searched=bool(q and q.strip()),
    )
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="oraone-invoices.csv"',
            "X-Invoice-Export-Truncated": "true" if truncated else "false",
        },
    )


@router.get("/invoices/{invoice_id}")
async def get_invoice_detail(
    invoice_id: UUID,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """One invoice record with its organization and subscription link.

    Same read-only rules as the list: nothing is created, charged,
    voided or sent, no payment provider is called, and provider
    identifiers and hosted invoice URLs are not exposed. The linked
    subscription is shown as it stands now. An invoice that does not
    exist answers 404; a store that cannot be read answers 503
    rather than pretending the record is absent.
    """
    try:
        detail = await svc.get_invoice_detail(db, invoice_id)
    except svc.InvoiceUnavailable:
        _audit(
            admin,
            "read",
            "platform_invoice",
            invoice_id=str(invoice_id),
            found=False,
            unavailable=True,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invoice records could not be read just now.",
        ) from None
    _audit(
        admin,
        "read",
        "platform_invoice",
        invoice_id=str(invoice_id),
        found=detail is not None,
    )
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice record not found.",
        )
    return detail


@router.get("/analytics/cohorts")
async def get_analytics_cohorts(
    weeks: int = Query(
        12,
        ge=4,
        le=26,
        description="Weekly signup cohorts to return, including the current partial week.",
    ),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Weekly signup cohort retention and the activation funnel.

    Aggregate counts from recorded timestamps only. Acquisition
    channel is not recorded at signup, so no channel funnel is
    offered; the response states that plainly.
    """
    _audit(admin, "read", "platform_analytics_cohorts", weeks=weeks)
    return await svc.cohort_analytics(db, weeks=weeks)


@router.get("/automation/runs")
async def get_automation_runs(
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(queued|running|awaiting_approval|completed|failed|cancelled)$",
        description="Narrow the run list to one recorded run status.",
    ),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Recorded workflow runs across every organization, newest first.

    Read-only drill-down: run/step inputs, outputs and step
    configuration are customer content and are never returned, and
    pausing a customer workflow from admin is not offered. An
    unreadable workflow store is reported as unavailable, not empty.
    """
    _audit(
        admin,
        "read",
        "platform_automation_runs",
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return await svc.list_automation_runs(
        db, status_filter=status_filter, limit=limit, offset=offset
    )


@router.get("/automation/runs/{run_id}")
async def get_automation_run_detail(
    run_id: UUID,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """One recorded workflow run with its step timeline.

    Same read-only, payload-free rules as the run list. A run that
    does not exist answers 404; a workflow store that cannot be read
    answers 503 rather than pretending the run is absent.
    """
    try:
        detail = await svc.get_automation_run(db, run_id)
    except svc.AutomationRunUnavailable:
        _audit(
            admin,
            "read",
            "platform_automation_run",
            run_id=str(run_id),
            found=False,
            unavailable=True,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Workflow runs could not be read just now.",
        ) from None
    _audit(
        admin,
        "read",
        "platform_automation_run",
        run_id=str(run_id),
        found=detail is not None,
    )
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workflow run not found.",
        )
    return detail


@router.get("/usage")
async def get_usage(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.usage(db)


@router.get("/security")
async def get_security(
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(open|acknowledged|resolved)$",
        description="Narrow the recent list to one triage state.",
    ),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.security(db, status_filter=status_filter)


@router.get("/security/events/{event_id}")
async def get_security_event_detail(
    event_id: UUID,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """One recorded security event in detail, read-only.

    Allow-listed safe fields only: the event's free-form description
    and metadata are detection detail that can carry payload content
    and are never returned, and assigning an event to an operator is
    not offered. An event that does not exist answers 404; a store
    that cannot be read answers 503 rather than pretending the event
    is absent. The read is audit-logged.
    """
    try:
        detail = await svc.get_security_event_detail(db, event_id)
    except svc.SecurityEventUnavailable:
        _audit(
            admin,
            "read",
            "platform_security_event",
            event_id=str(event_id),
            found=False,
            unavailable=True,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Security events could not be read just now.",
        ) from None
    _audit(
        admin,
        "read",
        "platform_security_event",
        event_id=str(event_id),
        found=detail is not None,
    )
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Security event not found.",
        )
    return detail


class SecurityEventResolveIn(BaseModel):
    """Optional operator note stored with the resolution."""

    note: Optional[str] = Field(default=None, max_length=1000)


async def _triage_security_event(
    event_id: UUID,
    request: Request,
    admin: PlatformAdminContext,
    db: AsyncSession,
    *,
    action: str,
    note: Optional[str] = None,
) -> dict[str, Any]:
    """Shared acknowledge/resolve handler: state machine + audit.

    The platform-admin dependency has already verified the role and
    stamped the RLS service context. Invalid transitions answer 409
    with the current state; repeating the current state's move is an
    idempotent 200 with ``changed: false`` and the original actor and
    timestamp preserved. Every accepted call is audit-logged.
    """
    try:
        if action == "acknowledge":
            event, changed, previous = await svc.acknowledge_security_event(
                db, event_id, actor_user_id=admin.user_id
            )
        else:
            event, changed, previous = await svc.resolve_security_event(
                db, event_id, actor_user_id=admin.user_id, note=note
            )
    except svc.SecurityEventNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Security event not found.",
        ) from None
    except svc.SecurityEventTransitionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from None
    result = svc.security_event_dict(event)
    _audit(
        admin,
        "update",
        "security_event",
        resource_id=str(event_id),
        before={"status": previous},
        after={"status": result["status"]},
        request=request,
        triage_action=action,
        changed=changed,
    )
    return {"event": result, "changed": changed}


@router.post("/security/events/{event_id}/acknowledge")
async def post_security_event_acknowledge(
    event_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Acknowledge an open security event (audit-logged, idempotent)."""
    return await _triage_security_event(
        event_id, request, admin, db, action="acknowledge"
    )


@router.post("/security/events/{event_id}/resolve")
async def post_security_event_resolve(
    event_id: UUID,
    payload: SecurityEventResolveIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Resolve an acknowledged security event (audit-logged, idempotent)."""
    return await _triage_security_event(
        event_id, request, admin, db, action="resolve", note=payload.note
    )


@router.get("/infrastructure")
async def get_infrastructure(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await svc.infrastructure(db)


@router.get("/releases")
async def get_releases(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await svc.releases(db)


@router.get("/legal")
async def get_legal(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Legal document versions and recorded signup consent, aggregated.

    Current Terms/Privacy/marketing version stamps with their approved
    state, and per-version granted/declined counts from the consent
    rows written at account creation. Aggregates only — no account
    identities. Accounts created before consent recording began have
    no rows and are not counted. The read is audit-logged.
    """
    from app.services.platform_admin.legal import legal_overview

    _audit(admin, "read", "platform_legal_overview")
    return await legal_overview(db)


@router.get("/legal/{document}")
async def get_legal_document(
    document: str,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """One signup document in detail: versions, trend, completeness.

    Per-version granted/declined counts with each version's share of
    recorded accounts, a trailing 12-month trend of recorded answers
    by UTC calendar month (current month partial, older answers
    counted separately), and how many accounts with consent records
    have no record for this document. Aggregates only — no account
    identities. A document that is not a signup document answers 404;
    a store that cannot be read answers 503 rather than pretending
    the document has no recorded consent. The read is audit-logged.
    """
    from app.services.platform_admin.legal import (
        LegalUnavailable,
        legal_document_detail,
    )

    try:
        detail = await legal_document_detail(db, document)
    except LegalUnavailable:
        _audit(
            admin,
            "read",
            "platform_legal_document",
            document=document,
            found=False,
            unavailable=True,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Legal consent records could not be read just now.",
        ) from None
    _audit(
        admin,
        "read",
        "platform_legal_document",
        document=document,
        found=detail is not None,
    )
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legal document not found.",
        )
    return detail


@router.get("/retention")
async def get_retention(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Retention windows and prune backlog for operational records.

    Per target: the window in days, the cutoff at one shared moment,
    total records in the target's row set, records past the window
    awaiting the next daily worker prune pass, and the oldest record
    in the set. Counts use the same target definitions the prune pass
    deletes by. Operational records only — customer/business data is
    never pruned by that pass and is not counted; pending/processing
    outbox rows are never pruned. Read-only: this endpoint deletes
    nothing. The latest recorded prune pass (recorded by the pass
    itself, atomically with its deletes; ``None`` until the first
    recorded pass) is included. The read is audit-logged.
    """
    from app.services.platform_admin.retention_status import retention_status

    _audit(admin, "read", "platform_retention_status")
    return await retention_status(db)


class PrivacyRequestCreateIn(BaseModel):
    """One privacy request recorded by an administrator.

    The request arrived through an existing channel (``source``);
    there is no public intake. ``received_at`` may be in the past
    when a request is recorded late, never in the future. The
    internal due target is derived server-side. Do not put identity
    documents or secrets in ``summary``.
    """

    request_type: str = Field(max_length=24)
    source: str = Field(default="email", max_length=24)
    requester_email: str = Field(max_length=255)
    requester_name: Optional[str] = Field(default=None, max_length=160)
    subject_user_id: Optional[UUID] = None
    summary: str = Field(max_length=2000)
    received_at: Optional[datetime] = None


class PrivacyRequestNoteIn(BaseModel):
    """Closing note: what was done, or why the request was refused."""

    note: Optional[str] = Field(default=None, max_length=1000)


class PrivacyRequestAssignIn(BaseModel):
    """Assignee platform-admin id, or null to unassign."""

    assignee_user_id: Optional[UUID] = None


@router.get("/privacy-requests")
async def get_privacy_requests(
    q: Optional[str] = Query(default=None, max_length=200),
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(received|identity_verification|in_progress|completed|rejected)$",
        description="Narrow the queue page to one workflow state.",
    ),
    request_type: Optional[str] = Query(
        None,
        pattern="^(access|export|correction|deletion|withdraw_consent|other)$",
        description="Narrow the queue to one request type.",
    ),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Data-subject request queue, oldest internal due date first.

    Tracking only: recording or completing a row never exports,
    corrects or deletes data by itself. ``due_at`` is an internal
    30-day operating target from receipt, not a legal deadline. The
    audit record carries the filter shape only, never requester
    details or summaries.
    """
    from app.services.platform_admin.privacy_requests import list_privacy_requests

    _audit(
        admin,
        "read",
        "privacy_requests",
        status=status_filter,
        request_type=request_type,
        limit=limit,
        offset=offset,
        searched=bool(q and q.strip()),
    )
    return await list_privacy_requests(
        db,
        q=q,
        status_filter=status_filter,
        request_type=request_type,
        limit=limit,
        offset=offset,
    )


@router.post("/privacy-requests", status_code=status.HTTP_201_CREATED)
async def post_privacy_request(
    payload: PrivacyRequestCreateIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Record a privacy request received through an existing channel.

    Audit-logged with type/source/status only — never the
    requester's email, name or summary.
    """
    from app.services.platform_admin.privacy_requests import (
        PrivacyRequestValidationError,
        create_privacy_request,
        privacy_request_dict,
    )

    try:
        row = await create_privacy_request(
            db,
            request_type=payload.request_type,
            source=payload.source,
            requester_email=payload.requester_email,
            requester_name=payload.requester_name,
            subject_user_id=payload.subject_user_id,
            summary=payload.summary,
            received_at=payload.received_at,
            actor_user_id=admin.user_id,
        )
    except PrivacyRequestValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from None
    result = privacy_request_dict(row)
    _audit(
        admin,
        "create",
        "privacy_request",
        resource_id=result["id"],
        request=request,
        after={"request_type": result["request_type"], "status": result["status"]},
        source=result["source"],
    )
    return {"request": result, "created": True}


async def _transition_privacy_request(
    request_id: UUID,
    request: Request,
    admin: PlatformAdminContext,
    db: AsyncSession,
    *,
    action: str,
    note: Optional[str] = None,
) -> dict[str, Any]:
    """Shared queue-move handler: state machine + audit.

    Invalid transitions answer 409 with the current state; repeating
    the move that produced the current state is an idempotent 200
    with ``changed: false``. Closing without a note answers 422.
    The audit record carries status/assignee ids only.
    """
    from app.services.platform_admin.privacy_requests import (
        PrivacyRequestNotFound,
        PrivacyRequestTransitionError,
        PrivacyRequestValidationError,
        privacy_request_dict,
        transition_privacy_request,
    )

    try:
        row, changed, previous = await transition_privacy_request(
            db, request_id, action=action, actor_user_id=admin.user_id, note=note
        )
    except PrivacyRequestNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Privacy request not found.",
        ) from None
    except PrivacyRequestTransitionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from None
    except PrivacyRequestValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from None
    result = privacy_request_dict(row)
    _audit(
        admin,
        "update",
        "privacy_request",
        resource_id=str(request_id),
        before={"status": previous},
        after={
            "status": result["status"],
            "assigned_to_user_id": result["assigned_to_user_id"],
        },
        request=request,
        privacy_action=action,
        changed=changed,
    )
    return {"request": result, "changed": changed}


@router.post("/privacy-requests/{request_id}/start-verification")
async def post_privacy_request_start_verification(
    request_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Begin identity verification for a received request (audit-logged)."""
    return await _transition_privacy_request(
        request_id, request, admin, db, action="start_verification"
    )


@router.post("/privacy-requests/{request_id}/mark-verified")
async def post_privacy_request_mark_verified(
    request_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Record identity as verified and move to in progress.

    Stamps who verified and when, and auto-assigns the actor when
    nobody is assigned yet. Verification itself happens outside
    this system; no identity documents are stored.
    """
    return await _transition_privacy_request(
        request_id, request, admin, db, action="mark_verified"
    )


@router.post("/privacy-requests/{request_id}/complete")
async def post_privacy_request_complete(
    request_id: UUID,
    payload: PrivacyRequestNoteIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Close an in-progress request as completed; a note is required.

    The note records what was actually done through the existing
    account controls — this endpoint itself changes no customer data.
    """
    return await _transition_privacy_request(
        request_id, request, admin, db, action="complete", note=payload.note
    )


@router.post("/privacy-requests/{request_id}/reject")
async def post_privacy_request_reject(
    request_id: UUID,
    payload: PrivacyRequestNoteIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Close an open request as rejected; the reason note is required."""
    return await _transition_privacy_request(
        request_id, request, admin, db, action="reject", note=payload.note
    )


@router.post("/privacy-requests/{request_id}/reopen")
async def post_privacy_request_reopen(
    request_id: UUID,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Reopen a closed request, clearing its closing note.

    Returns to in progress when identity was already verified,
    otherwise back to received.
    """
    return await _transition_privacy_request(
        request_id, request, admin, db, action="reopen"
    )


@router.post("/privacy-requests/{request_id}/assign")
async def post_privacy_request_assign(
    request_id: UUID,
    payload: PrivacyRequestAssignIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Assign an open request to a platform administrator, or unassign.

    The assignee is verified from the database row on every call;
    an unknown, non-administrator, suspended or deleted account is
    refused with 422 and nothing is written. A closed request
    answers 409 — reopen it before reassigning.
    """
    from app.services.platform_admin.privacy_requests import (
        PrivacyRequestAssigneeError,
        PrivacyRequestNotFound,
        PrivacyRequestTransitionError,
        assign_privacy_request,
        privacy_request_dict,
    )

    try:
        row, changed, previous_assignee = await assign_privacy_request(
            db, request_id, assignee_user_id=payload.assignee_user_id
        )
    except PrivacyRequestNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Privacy request not found.",
        ) from None
    except PrivacyRequestTransitionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from None
    except PrivacyRequestAssigneeError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        ) from None
    result = privacy_request_dict(row)
    _audit(
        admin,
        "update",
        "privacy_request",
        resource_id=str(request_id),
        before={"assigned_to_user_id": previous_assignee},
        after={"assigned_to_user_id": result["assigned_to_user_id"]},
        request=request,
        privacy_action="assign",
        changed=changed,
    )
    return {"request": result, "changed": changed}


@router.get("/slo")
async def get_slo(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Availability and latency SLOs measured from request buckets.

    Availability target 99.5% (the complement of the <0.5% 5xx
    error-rate target) and mean latency against the alert threshold,
    over trailing 24-hour, 7-day and 30-day windows with error-budget
    consumption. Request-success measured inside the platform, not an
    external uptime probe; empty windows report no data, never 100%.
    Aggregates only. The read is audit-logged.
    """
    from app.services.platform_admin.slo import slo_overview

    _audit(admin, "read", "platform_slo_overview")
    return await slo_overview(db)


@router.get("/console-health")
async def get_console_health(
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Real-data operations snapshot for the 20-section console checklist.

    Health/error-rate (vs the <0.5% target), AI usage and stored cost,
    automation runs, security events, support submissions, invoice
    records and backup visibility. Unknown figures are null/not_configured
    with a note, never fabricated. The read is audit-logged.
    """
    _audit(admin, "read", "platform_console_health")
    return await svc.console_health(db)


class BackupStatusRecordIn(BaseModel):
    """One backup / restore-drill outcome reported by the host or an admin.

    ``location_label`` is a plain label (for example "host backup
    directory"), never a path or URL; failures carry a short
    ``error_code``, never a raw message. Validation lives in
    ``app.services.platform_admin.backup_records``.
    """

    kind: str
    status: str
    mode: Optional[str] = None
    occurred_at: Optional[str] = None
    size_bytes: Optional[int] = None
    location_label: Optional[str] = None
    alembic_revision: Optional[str] = None
    error_code: Optional[str] = None
    idempotency_key: Optional[str] = None


async def _record_backup_status(
    payload: BackupStatusRecordIn, db: AsyncSession, *, source: str
) -> JSONResponse:
    from app.services.platform_admin.backup_records import (
        BackupRecordError,
        record_dict,
    )

    try:
        row, created = await svc.record_backup_status(
            db, payload.model_dump(), source=source
        )
    except BackupRecordError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        ) from None
    return JSONResponse(
        status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        content={"record": record_dict(row), "created": created},
    )


@router.get("/backup-status")
async def get_backup_status(
    limit: int = Query(20, ge=1, le=100),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Recorded backup/restore-drill state plus recent records.

    No record means never recorded (unknown), never a fabricated
    success; staleness and failure warnings are explicit. Audit-logged.
    """
    _audit(admin, "read", "platform_backup_status")
    summary = await svc.backup_record_summary(db)
    return {**summary, "recent": await svc.recent_backup_records(db, limit)}


@router.post("/backup-status")
async def post_backup_status_admin(
    payload: BackupStatusRecordIn,
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Record a manual backup/restore-drill outcome (audit-logged)."""
    response = await _record_backup_status(payload, db, source="admin")
    _audit(
        admin,
        "create",
        "platform_backup_status",
        request=request,
        after={"kind": payload.kind, "status": payload.status},
    )
    return response


@router.get("/alerts")
async def get_alerts(
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        pattern="^(firing|resolved)$",
        description="Narrow the list to one alert state.",
    ),
    limit: int = Query(50, ge=1, le=200),
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Recorded operational alerts, most recently evaluated first.

    A firing row means the condition was measured and recorded; the
    ``last_page_*`` fields say what operator paging actually did
    (sent, failed, pending, or not configured). Audit-logged.
    """
    from app.services.operational_alerts import alert_dict, list_alerts

    _audit(admin, "read", "platform_operational_alerts")
    rows = await list_alerts(db, status=status_filter, limit=limit)
    return {
        "alerts": [alert_dict(row) for row in rows],
        "status_filter": status_filter,
    }


@router.post("/alerts/evaluate-error-rate")
async def post_evaluate_error_rate(
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run one error-rate breach evaluation now (audit-logged).

    Measures the persisted hourly buckets over the trailing two
    buckets against the 0.5% target with a minimum-volume floor:
    fires or updates the ``error_rate_breach`` alert above target,
    resolves it at or below target on sufficient volume, and leaves
    it untouched on insufficient or unreadable data. Transitions
    page the operator webhook when one is configured.
    """
    from app.database.models.operations import OperationalAlertKind
    from app.services.operational_alerts import evaluate_error_rate_breach
    from app.services.operator_paging import (
        page_alert_transitions,
        snapshot_alerts,
    )

    keys = (OperationalAlertKind.ERROR_RATE_BREACH,)
    before = await snapshot_alerts(db, alert_keys=keys)
    result = await evaluate_error_rate_breach(db)
    await db.commit()
    outcomes = await page_alert_transitions(db, before=before, alert_keys=keys)
    payload = {
        **result.to_dict(),
        "paging": [outcome.to_dict() for outcome in outcomes],
    }
    _audit(
        admin,
        "create" if payload["decision"] == "firing" else "update",
        "platform_operational_alert",
        resource_id="error_rate_breach",
        request=request,
        after={
            "decision": payload["decision"],
            "error_rate_pct": payload["error_rate_pct"],
            "total_requests": payload["total_requests"],
            "server_errors": payload["server_errors"],
        },
    )
    return payload


@router.post("/alerts/evaluate-latency")
async def post_evaluate_latency(
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run one latency breach evaluation now (audit-logged).

    Measures the average recorded response duration over the
    trailing two hourly buckets against the configured threshold
    (``ORAONE_LATENCY_ALERT_THRESHOLD_MS``, default 1000ms, ``0``
    disables) with a minimum-sample floor: fires or updates the
    ``latency_breach`` alert above the threshold, resolves it at or
    below the threshold on sufficient samples, and leaves it
    untouched on insufficient or unreadable data. Transitions page
    the operator webhook when one is configured.
    """
    from app.database.models.operations import OperationalAlertKind
    from app.services.operational_alerts import evaluate_latency_breach
    from app.services.operator_paging import (
        page_alert_transitions,
        snapshot_alerts,
    )

    keys = (OperationalAlertKind.LATENCY_BREACH,)
    before = await snapshot_alerts(db, alert_keys=keys)
    result = await evaluate_latency_breach(db)
    await db.commit()
    outcomes = await page_alert_transitions(db, before=before, alert_keys=keys)
    payload = {
        **result.to_dict(),
        "paging": [outcome.to_dict() for outcome in outcomes],
    }
    _audit(
        admin,
        "create" if payload["decision"] == "firing" else "update",
        "platform_operational_alert",
        resource_id="latency_breach",
        request=request,
        after={
            "decision": payload["decision"],
            "avg_latency_ms": payload["avg_latency_ms"],
            "latency_sample_count": payload["latency_sample_count"],
            "threshold_ms": payload["threshold_ms"],
        },
    )
    return payload


@router.post("/alerts/evaluate-stale-signals")
async def post_evaluate_stale_signals(
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run one stale-signal evaluation now (audit-logged).

    Fires or updates the ``worker_stale`` alert when heartbeat rows
    exist but none is recent (never-seen or unreadable heartbeats
    leave it untouched), the ``security_unacknowledged`` alert when
    high/critical security events have sat open beyond the ageing
    threshold, and the ``backup_stale`` alert when recorded backup
    runs exist but the latest attempt failed or the last success is
    past the staleness threshold (never-recorded backups leave it
    untouched); each resolves when its condition clears.
    Transitions page the operator webhook when one is configured.
    """
    from app.database.models.operations import OperationalAlertKind
    from app.services.operator_paging import (
        page_alert_transitions,
        snapshot_alerts,
    )
    from app.services.stale_signal_alerts import evaluate_stale_signals

    keys = (
        OperationalAlertKind.WORKER_STALE,
        OperationalAlertKind.SECURITY_UNACKNOWLEDGED,
        OperationalAlertKind.BACKUP_STALE,
    )
    before = await snapshot_alerts(db, alert_keys=keys)
    result = await evaluate_stale_signals(db)
    await db.commit()
    outcomes = await page_alert_transitions(db, before=before, alert_keys=keys)
    payload = {
        **result.to_dict(),
        "paging": [outcome.to_dict() for outcome in outcomes],
    }
    firing = any(
        payload[key]["decision"] == "firing"
        for key in ("worker_stale", "security_unacknowledged", "backup_stale")
    )
    _audit(
        admin,
        "create" if firing else "update",
        "platform_operational_alert",
        resource_id="stale_signals",
        request=request,
        after={
            "worker_stale_decision": payload["worker_stale"]["decision"],
            "security_unacknowledged_decision": payload["security_unacknowledged"][
                "decision"
            ],
            "security_aged_count": payload["security_unacknowledged"]["aged_count"],
            "backup_stale_decision": payload["backup_stale"]["decision"],
            "backup_record_status": payload["backup_stale"]["record_status"],
        },
    )
    return payload


@router.post("/alerts/evaluate-all")
async def post_evaluate_all_alerts(
    request: Request,
    admin: PlatformAdminContext = Depends(get_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run every alert evaluation in one pass (audit-logged).

    The error-rate breach, latency breach and every stale-signal
    condition, each deciding independently under its own
    fail-closed rules, then operator paging for any transition. The
    periodic scheduler runs this same pass; calling it here
    evaluates and pages immediately.
    """
    from app.services.alert_evaluation import evaluate_all_alerts

    payload = await evaluate_all_alerts(db)
    firing = any(
        payload[key]["decision"] == "firing"
        for key in (
            "error_rate_breach",
            "latency_breach",
            "worker_stale",
            "security_unacknowledged",
            "backup_stale",
        )
    )
    _audit(
        admin,
        "create" if firing else "update",
        "platform_operational_alert",
        resource_id="all",
        request=request,
        after={
            "error_rate_breach_decision": payload["error_rate_breach"]["decision"],
            "latency_breach_decision": payload["latency_breach"]["decision"],
            "worker_stale_decision": payload["worker_stale"]["decision"],
            "security_unacknowledged_decision": payload["security_unacknowledged"][
                "decision"
            ],
            "backup_stale_decision": payload["backup_stale"]["decision"],
        },
    )
    return payload


# Host scripts have no user session: they authenticate with the shared
# recording token instead of a platform-admin login. Fail-closed when
# the token is not configured (see require_backup_recording_token).
internal_router = APIRouter(prefix="/api/internal", tags=["internal"])


@internal_router.post("/backup-status")
async def post_backup_status_host(
    payload: BackupStatusRecordIn,
    _auth: None = Depends(require_backup_recording_token),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Record one host backup/restore-drill run (token-authenticated)."""
    from app.services.audit import audit

    response = await _record_backup_status(payload, db, source="host")
    audit(
        "create",
        resource="platform_backup_status",
        organization_id="platform",
        user_id=None,
        meta={
            "actor": "host_backup_script",
            "kind": payload.kind,
            "status": payload.status,
        },
    )
    return response
