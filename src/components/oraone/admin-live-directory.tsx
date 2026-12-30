import { useCallback, useState } from "react";
import {
  assignAdminSupportTicket,
  listAdminContactSubmissions,
  listAdminUsers,
  listAllAdminAdministrators,
  reopenAdminSupportTicket,
  resolveAdminSupportTicket,
  startAdminSupportTicket,
  type AdminAdministrator,
  type AdminContactSubmission,
  type AdminSupportTicketStatus,
} from "@/lib/api/admin";
import { Button } from "@/components/ui/button";
import { ConfirmWrite, Panel, Table } from "./admin-live-shared";
import { num, useLoad, when } from "./admin-live-helpers";

// People panels for the live admin console: platform users and support
// submissions, both paged and searchable against the real endpoints.
// Split out of admin-live.tsx as a pure refactor; the public names are
// re-exported from admin-live.tsx.

const USERS_PAGE_SIZE = 50;

export function AdminLiveUsers() {
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const state = useLoad(
    useCallback(
      () => listAdminUsers(USERS_PAGE_SIZE, offset, submittedQuery || undefined),
      [offset, submittedQuery],
    ),
  );
  return (
    <Panel
      title="Platform users"
      summary="Registered accounts as stored on the server, newest first. This list is read-only — role changes and suspension are not offered here — and the server never sends credential or token material."
      state={state}
    >
      {(d) => (
        <>
          <form
            className="admin-filter"
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setSubmittedQuery(query.trim());
            }}
          >
            <label>
              Search by name or email{" "}
              <input
                type="search"
                value={query}
                maxLength={200}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <Button type="submit" size="sm" variant="outline">
              Search
            </Button>
            {submittedQuery && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQuery("");
                  setOffset(0);
                  setSubmittedQuery("");
                }}
              >
                Clear
              </Button>
            )}
          </form>
          <Table
            columns={[
              "User",
              "Platform role",
              "Account status",
              "Email verified",
              "Last sign-in",
              "Registered",
            ]}
            emptyText={
              submittedQuery ? "No users match this search." : "No user accounts exist yet."
            }
            rows={d.items.map((u) => ({
              id: u.id,
              cells: [
                u.full_name ? `${u.full_name} (${u.email})` : u.email,
                u.role,
                u.status,
                u.is_email_verified ? "Yes" : "No",
                when(u.last_login_at),
                when(u.created_at),
              ],
            }))}
          />
          <div className="admin-pagination">
            <p className="text-sm text-muted-foreground">
              {d.total === 0
                ? "Showing 0 users."
                : `Showing ${num(d.offset + 1)}–${num(d.offset + d.items.length)} of ${num(d.total)} users.`}
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - USERS_PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset + d.items.length >= d.total}
              onClick={() => setOffset(offset + USERS_PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}

const SUPPORT_PAGE_SIZE = 50;
const SUPPORT_TYPES = [
  { value: "", label: "All types" },
  { value: "contact", label: "Contact" },
  { value: "demo", label: "Demo" },
  { value: "sales", label: "Sales" },
] as const;

const TICKET_STATUS_LABELS: Record<AdminSupportTicketStatus, string> = {
  new: "New",
  in_progress: "In progress",
  resolved: "Resolved",
};

/** Display name for an administrator id, resolved from the directory. */
function adminLabel(adminsById: Map<string, AdminAdministrator>, userId: string | null): string {
  if (!userId) return "Unassigned";
  const admin = adminsById.get(userId);
  if (!admin) return "Platform administrator";
  return admin.full_name ? `${admin.full_name} (${admin.email})` : admin.email;
}

/**
 * Ticket controls for one submission: start a new ticket, resolve an
 * in-progress one (optional note), reopen a resolved one, and assign to
 * an active platform administrator (or unassign). Every write goes
 * through ConfirmWrite and the list reloads from the server afterwards,
 * so the status shown is always the server's state — a 409 refusal
 * keeps the dialog open with the server's message. A resolved ticket
 * cannot be assigned until it is reopened (the server refuses it too).
 */
function SupportTicketActions({
  ticket,
  assignableAdmins,
  adminsById,
  adminsReady,
  onChanged,
}: {
  ticket: AdminContactSubmission;
  assignableAdmins: AdminAdministrator[];
  adminsById: Map<string, AdminAdministrator>;
  adminsReady: boolean;
  onChanged: (notice: string) => void;
}) {
  const [note, setNote] = useState("");
  const currentAssignee = ticket.assigned_to_user_id ?? "";
  const [assigneeDraft, setAssigneeDraft] = useState(currentAssignee);
  const assigneeChanged = assigneeDraft !== currentAssignee;
  const draftLabel = assigneeDraft ? adminLabel(adminsById, assigneeDraft) : "nobody (unassigned)";
  // The current assignee stays selectable even if they are no longer an
  // active administrator, so the select never shows a value it lacks.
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
  return (
    <span className="flex flex-wrap items-center gap-2">
      {ticket.ticket_status === "new" && (
        <ConfirmWrite
          triggerLabel="Start"
          title="Start work on this request?"
          description={`The request from ${ticket.name} will move to in progress. If nobody is assigned yet, it is assigned to your account. This is recorded in the audit log.`}
          confirmLabel="Start work"
          onConfirm={async () => {
            const result = await startAdminSupportTicket(ticket.id);
            onChanged(
              `Saved. The server confirmed the request from ${ticket.name} is now ${TICKET_STATUS_LABELS[result.ticket.ticket_status].toLowerCase()}.`,
            );
          }}
        />
      )}
      {ticket.ticket_status === "in_progress" && (
        <ConfirmWrite
          triggerLabel="Resolve"
          title="Resolve this request?"
          description={`The request from ${ticket.name} will be marked resolved. This is recorded in the audit log; it can be reopened afterwards if needed.`}
          confirmLabel="Resolve ticket"
          onConfirm={async () => {
            const result = await resolveAdminSupportTicket(ticket.id, note.trim() || undefined);
            onChanged(
              `Saved. The server confirmed the request from ${ticket.name} is now ${TICKET_STATUS_LABELS[result.ticket.ticket_status].toLowerCase()}.`,
            );
          }}
        >
          <label className="text-sm">
            Resolution note (optional){" "}
            <textarea
              value={note}
              maxLength={1000}
              rows={3}
              onChange={(e) => setNote(e.target.value)}
              placeholder="What was done or answered"
            />
          </label>
        </ConfirmWrite>
      )}
      {ticket.ticket_status === "resolved" && (
        <ConfirmWrite
          triggerLabel="Reopen"
          title="Reopen this request?"
          description={`The request from ${ticket.name} will move back to in progress and its resolution note will be cleared. This is recorded in the audit log.`}
          confirmLabel="Reopen ticket"
          onConfirm={async () => {
            const result = await reopenAdminSupportTicket(ticket.id);
            onChanged(
              `Saved. The server confirmed the request from ${ticket.name} is now ${TICKET_STATUS_LABELS[result.ticket.ticket_status].toLowerCase()}.`,
            );
          }}
        />
      )}
      {ticket.ticket_status !== "resolved" && (
        <>
          <label className="text-sm">
            Assignee{" "}
            <select
              aria-label={`Assignee for request from ${ticket.name}`}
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
            description={`The request from ${ticket.name} will be assigned to ${draftLabel}. Only active platform administrators can be assigned, and the change is recorded in the audit log.`}
            confirmLabel="Save assignment"
            onConfirm={async () => {
              const result = await assignAdminSupportTicket(ticket.id, assigneeDraft || null);
              onChanged(
                result.ticket.assigned_to_user_id
                  ? `Saved. The server confirmed the request from ${ticket.name} is assigned to ${adminLabel(adminsById, result.ticket.assigned_to_user_id)}.`
                  : `Saved. The server confirmed the request from ${ticket.name} is unassigned.`,
              );
            }}
          />
        </>
      )}
    </span>
  );
}

/**
 * Support inbox: the public contact/demo/sales submissions stored by
 * POST /api/contact, newest first, with the ticket workflow controls
 * (start / resolve / reopen / assign) over the server-side status and
 * assignment. Replying still happens from the team's mailbox (the
 * mailto link) — there is no in-console reply or SLA tracking.
 */
export function AdminLiveSupport() {
  const [copiedId, setCopiedId] = useState("");
  const [copyFailedId, setCopyFailedId] = useState("");
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [type, setType] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | AdminSupportTicketStatus>("");
  const [assigneeFilter, setAssigneeFilter] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const state = useLoad(
    useCallback(() => {
      // `refresh` is the reload key after a confirmed ticket write.
      void refresh;
      return listAdminContactSubmissions(
        SUPPORT_PAGE_SIZE,
        offset,
        submittedQuery || undefined,
        type || undefined,
        statusFilter || undefined,
        assigneeFilter || undefined,
      );
    }, [offset, submittedQuery, type, statusFilter, assigneeFilter, refresh]),
  );
  // Assignee names and the assign/filter options come from the
  // administrator directory, loaded in full so every administrator is
  // pickable however many user accounts exist. If this load fails,
  // assignment is unavailable but status controls still work.
  const adminsState = useLoad(useCallback(() => listAllAdminAdministrators(), []));
  const admins = adminsState.kind === "ready" ? adminsState.data.items : [];
  const adminsById = new Map(admins.map((a) => [a.id, a]));
  const assignableAdmins = admins.filter((a) => a.status === "active");
  const filtered = Boolean(submittedQuery || type || statusFilter || assigneeFilter);
  return (
    <Panel
      title="Support inbox"
      summary="Contact, demo and sales requests sent from the public site, newest first. Start, resolve, reopen and assign requests here; every change asks for confirmation and is recorded in the audit log. Replying still happens from the team mailbox — there is no in-console reply or SLA tracking."
      state={state}
    >
      {(d) => (
        <>
          <p className="text-sm text-muted-foreground">
            {d.by_status
              .map((row) => `${num(row.count)} ${TICKET_STATUS_LABELS[row.status].toLowerCase()}`)
              .join(" · ")}{" "}
            under the current search and type filters.
          </p>
          {adminsState.kind === "error" && (
            <p role="alert" className="text-sm">
              The administrator list could not be loaded, so assignment and the assignee filter are
              unavailable. {adminsState.message}
            </p>
          )}
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}
          <form
            className="admin-filter"
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setSubmittedQuery(query.trim());
            }}
          >
            <label>
              Search name, email, company or message{" "}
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
                value={type}
                onChange={(e) => {
                  setOffset(0);
                  setType(e.target.value);
                }}
              >
                {SUPPORT_TYPES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Ticket status{" "}
              <select
                value={statusFilter}
                onChange={(e) => {
                  setOffset(0);
                  setStatusFilter(e.target.value as "" | AdminSupportTicketStatus);
                }}
              >
                <option value="">All statuses</option>
                {(Object.keys(TICKET_STATUS_LABELS) as AdminSupportTicketStatus[]).map((status) => (
                  <option key={status} value={status}>
                    {TICKET_STATUS_LABELS[status]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Assigned to{" "}
              <select
                value={assigneeFilter}
                disabled={adminsState.kind !== "ready"}
                onChange={(e) => {
                  setOffset(0);
                  setAssigneeFilter(e.target.value);
                }}
              >
                <option value="">All assignees</option>
                {admins.map((admin) => (
                  <option key={admin.id} value={admin.id}>
                    {admin.full_name ? `${admin.full_name} (${admin.email})` : admin.email}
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
                  setType("");
                  setStatusFilter("");
                  setAssigneeFilter("");
                }}
              >
                Clear
              </Button>
            )}
          </form>
          <Table
            columns={[
              "Received",
              "Type",
              "From",
              "Message",
              "Status",
              "Assignee",
              "Ticket",
              "Reply",
            ]}
            emptyText={
              filtered
                ? "No requests match this filter."
                : "No contact, demo or sales requests have been received yet."
            }
            rows={d.items.map((s) => ({
              id: s.id,
              cells: [
                when(s.created_at),
                s.type,
                s.company ? `${s.name} (${s.email}, ${s.company})` : `${s.name} (${s.email})`,
                s.message,
                <span key="status">
                  <span
                    className={`status-pill ${s.ticket_status === "resolved" ? "" : "planned"}`}
                  >
                    {TICKET_STATUS_LABELS[s.ticket_status]}
                  </span>
                  {s.status_changed_at && (
                    <span className="block text-sm text-muted-foreground">
                      Changed {when(s.status_changed_at)}
                      {s.status_changed_by_user_id
                        ? ` by ${adminLabel(adminsById, s.status_changed_by_user_id)}`
                        : ""}
                    </span>
                  )}
                  {s.ticket_status === "resolved" && s.resolution_note && (
                    <span className="block text-sm text-muted-foreground">
                      Resolution: {s.resolution_note}
                    </span>
                  )}
                </span>,
                <span key="assignee">
                  {adminLabel(adminsById, s.assigned_to_user_id)}
                  {s.assigned_at && (
                    <span className="block text-sm text-muted-foreground">
                      Assigned {when(s.assigned_at)}
                    </span>
                  )}
                </span>,
                <SupportTicketActions
                  key={`actions-${s.ticket_status}-${s.assigned_to_user_id ?? ""}`}
                  ticket={s}
                  assignableAdmins={assignableAdmins}
                  adminsById={adminsById}
                  adminsReady={adminsState.kind === "ready"}
                  onChanged={(message) => {
                    setNotice(message);
                    setRefresh((value) => value + 1);
                  }}
                />,
                <span key="reply" className="flex flex-wrap items-center gap-2">
                  <a
                    href={`mailto:${s.email}`}
                    className="inline-flex min-h-11 items-center underline outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    Reply by email
                  </a>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="min-h-11"
                    aria-label={`Copy email address for ${s.name}`}
                    onClick={async () => {
                      try {
                        await navigator.clipboard.writeText(s.email);
                        setCopiedId(s.id);
                        setCopyFailedId("");
                      } catch {
                        setCopiedId("");
                        setCopyFailedId(s.id);
                      }
                    }}
                  >
                    Copy email
                  </Button>
                  {copiedId === s.id && (
                    <span role="status" className="text-sm">
                      Email copied.
                    </span>
                  )}
                  {copyFailedId === s.id && (
                    <span role="alert" className="text-sm">
                      Copy failed — the address is in the From column.
                    </span>
                  )}
                </span>,
              ],
            }))}
          />
          <div className="admin-pagination">
            <p className="text-sm text-muted-foreground">
              {d.total === 0
                ? "Showing 0 requests."
                : `Showing ${num(d.offset + 1)}–${num(d.offset + d.items.length)} of ${num(d.total)} requests.`}
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - SUPPORT_PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={offset + d.items.length >= d.total}
              onClick={() => setOffset(offset + SUPPORT_PAGE_SIZE)}
            >
              Next
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}
