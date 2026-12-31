import { useCallback, useState } from "react";
import { listAllAdminAdministrators, type AdminAdministrator } from "@/lib/api/admin";
import {
  assignAdminPrivacyRequest,
  completeAdminPrivacyRequest,
  createAdminPrivacyRequest,
  listAdminPrivacyRequests,
  markAdminPrivacyVerified,
  rejectAdminPrivacyRequest,
  reopenAdminPrivacyRequest,
  startAdminPrivacyVerification,
  type AdminPrivacyRequest,
  type AdminPrivacyRequestSource,
  type AdminPrivacyRequestStatus,
  type AdminPrivacyRequestType,
} from "@/lib/api/admin-privacy";
import { Button } from "@/components/ui/button";
import { ConfirmWrite, Panel, Table } from "./admin-live-shared";
import { num, useLoad, when } from "./admin-live-helpers";

// Data-subject (privacy) request queue for the Legal & Privacy page.
//
// Tracking only: requests arrive through existing channels (team
// mailbox, contact form, account settings) and an administrator
// records them here — there is no public intake, and completing a
// row never exports, corrects or deletes data by itself. The work
// happens through the existing account controls; the closing note
// records what was done. Identity verification happens outside this
// system and only its outcome (who, when) is recorded — never store
// identity documents or secrets in a summary or note. The due date
// is an internal 30-day operating target from receipt, not a legal
// deadline promised to the requester.

const PAGE_SIZE = 50;

const TYPE_LABELS: Record<AdminPrivacyRequestType, string> = {
  access: "Access",
  export: "Export",
  correction: "Correction",
  deletion: "Deletion",
  withdraw_consent: "Withdraw consent",
  other: "Other",
};

const STATUS_LABELS: Record<AdminPrivacyRequestStatus, string> = {
  received: "Received",
  identity_verification: "Identity verification",
  in_progress: "In progress",
  completed: "Completed",
  rejected: "Rejected",
};

const SOURCE_LABELS: Record<AdminPrivacyRequestSource, string> = {
  email: "Email",
  contact_form: "Contact form",
  account_settings: "Account settings",
  other: "Other channel",
};

const OPEN_STATUSES: AdminPrivacyRequestStatus[] = [
  "received",
  "identity_verification",
  "in_progress",
];

function dueLine(request: AdminPrivacyRequest): string {
  switch (request.due_state) {
    case "overdue":
      return `Overdue against the internal target — was due ${when(request.due_at)}.`;
    case "due_soon":
      return `Due soon against the internal target — by ${when(request.due_at)}.`;
    case "within_target":
      return `Within the internal target — by ${when(request.due_at)}.`;
    case "closed_on_time":
      return "Closed within the internal target.";
    case "closed_late":
      return "Closed after the internal target.";
    case "unknown":
      return "Internal target state unknown — the stored times cannot decide it.";
  }
}

function adminLabel(adminsById: Map<string, AdminAdministrator>, userId: string | null): string {
  if (!userId) return "Unassigned";
  const admin = adminsById.get(userId);
  if (!admin) return "Platform administrator";
  return admin.full_name ? `${admin.full_name} (${admin.email})` : admin.email;
}

function PrivacyRequestActions({
  request,
  assignableAdmins,
  adminsById,
  adminsReady,
  onChanged,
}: {
  request: AdminPrivacyRequest;
  assignableAdmins: AdminAdministrator[];
  adminsById: Map<string, AdminAdministrator>;
  adminsReady: boolean;
  onChanged: (notice: string) => void;
}) {
  const [completeNote, setCompleteNote] = useState("");
  const [rejectNote, setRejectNote] = useState("");
  const currentAssignee = request.assigned_to_user_id ?? "";
  const [assigneeDraft, setAssigneeDraft] = useState(currentAssignee);
  const assigneeChanged = assigneeDraft !== currentAssignee;
  const draftLabel = assigneeDraft ? adminLabel(adminsById, assigneeDraft) : "nobody (unassigned)";
  const who = request.requester_name ?? request.requester_email;
  const closed = !OPEN_STATUSES.includes(request.status);
  const assigneeOptions = assignableAdmins.some((a) => a.id === currentAssignee)
    ? assignableAdmins
    : currentAssignee
      ? [
          ...assignableAdmins,
          adminsById.get(currentAssignee) ?? {
            id: currentAssignee,
            email: "Platform administrator",
            full_name: null,
            role: "admin",
            status: "active",
          },
        ]
      : assignableAdmins;

  const confirm = (result: { request: AdminPrivacyRequest }, verb: string) => {
    onChanged(
      `Saved. The server confirmed the ${TYPE_LABELS[result.request.request_type].toLowerCase()} request from ${who} is now ${STATUS_LABELS[result.request.status].toLowerCase()} (${verb}).`,
    );
  };

  return (
    <span className="flex flex-wrap items-center gap-2">
      {request.status === "received" && (
        <ConfirmWrite
          triggerLabel="Start verification"
          title="Start identity verification?"
          description={`The request from ${who} will move to identity verification. Verify the requester's identity outside this system — never ask them to send identity documents into this queue. This is recorded in the audit log.`}
          confirmLabel="Start verification"
          onConfirm={async () => {
            confirm(await startAdminPrivacyVerification(request.id), "verification started");
          }}
        />
      )}
      {request.status === "identity_verification" && (
        <ConfirmWrite
          triggerLabel="Mark verified"
          title="Mark identity as verified?"
          description={`This records that you verified the identity of ${who} outside this system, moves the request to in progress, and assigns it to your account if nobody is assigned yet. Only mark this once verification is actually done. This is recorded in the audit log.`}
          confirmLabel="Identity verified"
          onConfirm={async () => {
            confirm(await markAdminPrivacyVerified(request.id), "identity verified");
          }}
        />
      )}
      {request.status === "in_progress" && (
        <ConfirmWrite
          triggerLabel="Complete"
          title="Complete this privacy request?"
          description={`The request from ${who} will be marked completed. Completing the row changes no customer data by itself — only confirm once the work is actually done through the existing account controls and the requester has been answered. A note is required and this is recorded in the audit log.`}
          confirmLabel="Complete request"
          onConfirm={async () => {
            if (!completeNote.trim()) {
              throw new Error("A note saying what was done is required.");
            }
            confirm(
              await completeAdminPrivacyRequest(request.id, completeNote.trim()),
              "completed",
            );
          }}
        >
          <label className="text-sm">
            What was done (required){" "}
            <textarea
              value={completeNote}
              maxLength={1000}
              rows={3}
              onChange={(e) => setCompleteNote(e.target.value)}
              placeholder="For example: export sent to the verified email address"
            />
          </label>
        </ConfirmWrite>
      )}
      {!closed && (
        <ConfirmWrite
          triggerLabel="Reject"
          title="Reject this privacy request?"
          description={`The request from ${who} will be closed as rejected. A reason is required; make sure the requester is told the reason through the channel they used. This is recorded in the audit log and the request can be reopened afterwards.`}
          confirmLabel="Reject request"
          onConfirm={async () => {
            if (!rejectNote.trim()) {
              throw new Error("A reason for refusing is required.");
            }
            confirm(await rejectAdminPrivacyRequest(request.id, rejectNote.trim()), "rejected");
          }}
        >
          <label className="text-sm">
            Reason for refusing (required){" "}
            <textarea
              value={rejectNote}
              maxLength={1000}
              rows={3}
              onChange={(e) => setRejectNote(e.target.value)}
              placeholder="Why this request cannot be carried out"
            />
          </label>
        </ConfirmWrite>
      )}
      {closed && (
        <ConfirmWrite
          triggerLabel="Reopen"
          title="Reopen this privacy request?"
          description={`The request from ${who} will reopen and its closing note will be cleared. It returns to in progress if identity was already verified, otherwise back to received. This is recorded in the audit log.`}
          confirmLabel="Reopen request"
          onConfirm={async () => {
            confirm(await reopenAdminPrivacyRequest(request.id), "reopened");
          }}
        />
      )}
      {!closed && (
        <>
          <label className="text-sm">
            Assignee{" "}
            <select
              aria-label={`Assignee for privacy request from ${who}`}
              value={assigneeDraft}
              disabled={!adminsReady}
              onChange={(e) => setAssigneeDraft(e.target.value)}
            >
              <option value="">Unassigned</option>
              {assigneeOptions.map((admin) => (
                <option key={admin.id} value={admin.id}>
                  {admin.full_name ? `${admin.full_name} (${admin.email})` : admin.email}
                </option>
              ))}
            </select>
          </label>
          <ConfirmWrite
            triggerLabel="Assign"
            triggerDisabled={!adminsReady || !assigneeChanged}
            title="Change the assignee?"
            description={`The request from ${who} will be assigned to ${draftLabel}. Only active platform administrators can be assigned, and the change is recorded in the audit log.`}
            confirmLabel="Save assignment"
            onConfirm={async () => {
              const result = await assignAdminPrivacyRequest(request.id, assigneeDraft || null);
              onChanged(
                result.request.assigned_to_user_id
                  ? `Saved. The server confirmed the request from ${who} is assigned to ${adminLabel(adminsById, result.request.assigned_to_user_id)}.`
                  : `Saved. The server confirmed the request from ${who} is unassigned.`,
              );
            }}
          />
        </>
      )}
    </span>
  );
}

export function AdminLivePrivacyRequests() {
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | AdminPrivacyRequestStatus>("");
  const [typeFilter, setTypeFilter] = useState<"" | AdminPrivacyRequestType>("");
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);

  // Record-a-request form. The write itself goes through the
  // confirmation dialog; the server validates everything again.
  const [formType, setFormType] = useState<AdminPrivacyRequestType>("access");
  const [formSource, setFormSource] = useState<AdminPrivacyRequestSource>("email");
  const [formEmail, setFormEmail] = useState("");
  const [formName, setFormName] = useState("");
  const [formSummary, setFormSummary] = useState("");
  const [formReceived, setFormReceived] = useState("");
  const formValid =
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formEmail.trim()) && formSummary.trim().length > 0;

  const state = useLoad(
    useCallback(() => {
      void refresh; // reload key after a confirmed write
      return listAdminPrivacyRequests(
        PAGE_SIZE,
        offset,
        submittedQuery || undefined,
        statusFilter || undefined,
        typeFilter || undefined,
      );
    }, [offset, submittedQuery, statusFilter, typeFilter, refresh]),
  );
  const adminsState = useLoad(useCallback(() => listAllAdminAdministrators(), []));
  const admins = adminsState.kind === "ready" ? adminsState.data.items : [];
  const adminsById = new Map(admins.map((a) => [a.id, a]));
  const assignableAdmins = admins.filter((a) => a.status === "active");
  const filtered = Boolean(submittedQuery || statusFilter || typeFilter);

  const changed = (message: string) => {
    setNotice(message);
    setRefresh((value) => value + 1);
  };

  return (
    <Panel
      title="Privacy requests"
      summary="Data-subject requests (access, export, correction, deletion, consent withdrawal) recorded by an administrator after they arrive through the team mailbox, the contact form or account settings — there is no public intake form. This queue tracks the work only: completing a row never exports, corrects or deletes data by itself, so carry the work out through the existing account controls and record what was done. Identity must be marked verified before work starts. The due date is an internal 30-day operating target from receipt, not a legal deadline."
      state={state}
    >
      {(d) => (
        <>
          <p className="text-sm text-muted-foreground">
            {d.by_status
              .map((row) => `${num(row.count)} ${STATUS_LABELS[row.status].toLowerCase()}`)
              .join(" · ")}{" "}
            under the current search and type filters. {num(d.overdue_count)} open{" "}
            {d.overdue_count === 1 ? "request is" : "requests are"} overdue against the internal{" "}
            {num(d.internal_target_days)}-day target.
          </p>
          {adminsState.kind === "error" && (
            <p role="alert" className="text-sm">
              The administrator list could not be loaded, so assignment is unavailable.{" "}
              {adminsState.message}
            </p>
          )}
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}

          <h3>Record a request</h3>
          <p className="text-sm text-muted-foreground">
            Record a request that arrived through an existing channel. Keep the summary minimal —
            never paste identity documents, passwords or other secrets here.
          </p>
          <form className="admin-filter" onSubmit={(e) => e.preventDefault()}>
            <label>
              Type{" "}
              <select
                value={formType}
                onChange={(e) => setFormType(e.target.value as AdminPrivacyRequestType)}
              >
                {(Object.keys(TYPE_LABELS) as AdminPrivacyRequestType[]).map((type) => (
                  <option key={type} value={type}>
                    {TYPE_LABELS[type]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Arrived via{" "}
              <select
                value={formSource}
                onChange={(e) => setFormSource(e.target.value as AdminPrivacyRequestSource)}
              >
                {(Object.keys(SOURCE_LABELS) as AdminPrivacyRequestSource[]).map((source) => (
                  <option key={source} value={source}>
                    {SOURCE_LABELS[source]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Requester email{" "}
              <input
                type="email"
                value={formEmail}
                maxLength={255}
                required
                onChange={(e) => setFormEmail(e.target.value)}
              />
            </label>
            <label>
              Requester name (optional){" "}
              <input
                type="text"
                value={formName}
                maxLength={160}
                onChange={(e) => setFormName(e.target.value)}
              />
            </label>
            <label>
              Received on (optional, if recorded late){" "}
              <input
                type="date"
                value={formReceived}
                onChange={(e) => setFormReceived(e.target.value)}
              />
            </label>
            <label>
              What was asked for{" "}
              <textarea
                value={formSummary}
                maxLength={2000}
                rows={3}
                required
                onChange={(e) => setFormSummary(e.target.value)}
                placeholder="Short summary of the request"
              />
            </label>
            <ConfirmWrite
              triggerLabel="Record request"
              triggerDisabled={!formValid}
              title="Record this privacy request?"
              description={`A ${TYPE_LABELS[formType].toLowerCase()} request from ${formEmail.trim()} will be added to the queue as received, with an internal due target ${num(d.internal_target_days)} days from receipt. Recording it changes no customer data. This is recorded in the audit log.`}
              confirmLabel="Record request"
              onConfirm={async () => {
                const result = await createAdminPrivacyRequest({
                  request_type: formType,
                  source: formSource,
                  requester_email: formEmail.trim(),
                  ...(formName.trim() ? { requester_name: formName.trim() } : {}),
                  summary: formSummary.trim(),
                  ...(formReceived
                    ? { received_at: new Date(`${formReceived}T00:00:00Z`).toISOString() }
                    : {}),
                });
                setFormEmail("");
                setFormName("");
                setFormSummary("");
                setFormReceived("");
                setOffset(0);
                changed(
                  `Saved. The server recorded the ${TYPE_LABELS[result.request.request_type].toLowerCase()} request as ${STATUS_LABELS[result.request.status].toLowerCase()}.`,
                );
              }}
            />
          </form>

          <form
            className="admin-filter"
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setSubmittedQuery(query.trim());
            }}
          >
            <label>
              Search email, name or summary{" "}
              <input
                type="search"
                value={query}
                maxLength={200}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label>
              Type{" "}
              <select
                value={typeFilter}
                onChange={(e) => {
                  setOffset(0);
                  setTypeFilter(e.target.value as "" | AdminPrivacyRequestType);
                }}
              >
                <option value="">All types</option>
                {(Object.keys(TYPE_LABELS) as AdminPrivacyRequestType[]).map((type) => (
                  <option key={type} value={type}>
                    {TYPE_LABELS[type]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Status{" "}
              <select
                value={statusFilter}
                onChange={(e) => {
                  setOffset(0);
                  setStatusFilter(e.target.value as "" | AdminPrivacyRequestStatus);
                }}
              >
                <option value="">All statuses</option>
                {(Object.keys(STATUS_LABELS) as AdminPrivacyRequestStatus[]).map((status) => (
                  <option key={status} value={status}>
                    {STATUS_LABELS[status]}
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit" size="sm" variant="outline">
              Search
            </Button>
            {filtered && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQuery("");
                  setOffset(0);
                  setSubmittedQuery("");
                  setStatusFilter("");
                  setTypeFilter("");
                }}
              >
                Clear
              </Button>
            )}
          </form>

          <Table
            columns={["Received", "Type", "Requester", "Summary", "Status", "Assignee", "Actions"]}
            emptyText={
              filtered
                ? "No privacy requests match this filter."
                : "No privacy requests have been recorded yet. When one arrives through the team mailbox, the contact form or account settings, record it above so it is tracked to completion."
            }
            rows={d.items.map((r) => ({
              id: r.id,
              cells: [
                <span key="received">
                  {when(r.received_at)}
                  <span className="block text-sm text-muted-foreground">
                    via {SOURCE_LABELS[r.source]}
                  </span>
                </span>,
                TYPE_LABELS[r.request_type],
                r.requester_name ? `${r.requester_name} (${r.requester_email})` : r.requester_email,
                r.summary,
                <span key="status">
                  <span
                    className={`status-pill ${OPEN_STATUSES.includes(r.status) ? "planned" : ""}`}
                  >
                    {STATUS_LABELS[r.status]}
                  </span>
                  {r.identity_verified_at && (
                    <span className="block text-sm text-muted-foreground">
                      Identity verified {when(r.identity_verified_at)}
                      {r.identity_verified_by_user_id
                        ? ` by ${adminLabel(adminsById, r.identity_verified_by_user_id)}`
                        : ""}
                    </span>
                  )}
                  {r.status_changed_at && (
                    <span className="block text-sm text-muted-foreground">
                      Changed {when(r.status_changed_at)}
                      {r.status_changed_by_user_id
                        ? ` by ${adminLabel(adminsById, r.status_changed_by_user_id)}`
                        : ""}
                    </span>
                  )}
                  {r.completion_note && (
                    <span className="block text-sm text-muted-foreground">
                      {r.status === "rejected" ? "Reason" : "Completion"}: {r.completion_note}
                    </span>
                  )}
                  <span className="block text-sm text-muted-foreground">{dueLine(r)}</span>
                </span>,
                <span key="assignee">
                  {adminLabel(adminsById, r.assigned_to_user_id)}
                  {r.assigned_at && (
                    <span className="block text-sm text-muted-foreground">
                      Assigned {when(r.assigned_at)}
                    </span>
                  )}
                </span>,
                <PrivacyRequestActions
                  key={`actions-${r.status}-${r.assigned_to_user_id ?? ""}`}
                  request={r}
                  assignableAdmins={assignableAdmins}
                  adminsById={adminsById}
                  adminsReady={adminsState.kind === "ready"}
                  onChanged={changed}
                />,
              ],
            }))}
          />
          <div className="admin-pagination">
            <p className="text-sm text-muted-foreground">
              {d.total === 0
                ? "Showing 0 requests."
                : `Showing ${num(d.offset + 1)}–${num(d.offset + d.items.length)} of ${num(d.total)} requests, oldest internal due date first.`}
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset + d.items.length >= d.total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}
