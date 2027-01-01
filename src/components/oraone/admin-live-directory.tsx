import { useCallback, useState } from "react";
import {
  assignAdminSupportTicket,
  changeAdminUserRole,
  createAdminSupportTicketReply,
  getAdminUser,
  listAdminContactSubmissions,
  listAdminSupportTicketReplies,
  listAdminUsers,
  listAllAdminAdministrators,
  reactivateAdminUser,
  reopenAdminSupportTicket,
  resolveAdminSupportTicket,
  signOutAdminUser,
  startAdminSupportTicket,
  suspendAdminUser,
  type AdminAdministrator,
  type AdminContactSubmission,
  type AdminPlatformUser,
  type AdminPlatformUserDetail,
  type AdminSupportTicketReply,
  type AdminSupportTicketSlaState,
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

/** Platform roles the console may grant; super administrator is excluded. */
const ASSIGNABLE_ROLES = ["admin", "manager", "user"] as const;

function userLabel(user: AdminPlatformUser): string {
  return user.full_name ? `${user.full_name} (${user.email})` : user.email;
}

/**
 * Account controls for one platform user: change the platform role,
 * suspend or reactivate the account, and sign it out everywhere. Every
 * write goes through ConfirmWrite and the list reloads from the server
 * afterwards. The server refuses the caller's own account, super
 * administrator accounts, and peer administrators for an admin caller —
 * a refusal keeps the dialog open with the server's message, so no
 * control here can claim a change the server did not make.
 */
function PlatformUserActions({
  user,
  onChanged,
}: {
  user: AdminPlatformUser;
  onChanged: (notice: string) => void;
}) {
  const [roleDraft, setRoleDraft] = useState(user.role);
  if (user.role === "super_admin") {
    return (
      <span className="text-sm text-muted-foreground">
        Super administrator accounts are not controlled from the console.
      </span>
    );
  }
  const roleChanged = roleDraft !== user.role;
  return (
    <span className="flex flex-wrap items-center gap-2">
      <label className="text-sm">
        Role{" "}
        <select
          aria-label={`Platform role for ${user.email}`}
          value={roleDraft}
          onChange={(e) => setRoleDraft(e.target.value)}
        >
          {ASSIGNABLE_ROLES.map((role) => (
            <option key={role} value={role}>
              {role}
            </option>
          ))}
        </select>
      </label>
      <ConfirmWrite
        triggerLabel="Change role"
        triggerDisabled={!roleChanged}
        title="Change this account's platform role?"
        description={`${userLabel(user)} will move from ${user.role} to ${roleDraft}. Platform roles decide who can open this console; the change is recorded in the audit log.`}
        confirmLabel="Save role"
        onConfirm={async () => {
          const result = await changeAdminUserRole(user.id, roleDraft);
          onChanged(
            `Saved. The server confirmed ${userLabel(result.user)} now has the ${result.user.role} platform role.`,
          );
        }}
      />
      {user.status === "active" && (
        <ConfirmWrite
          triggerLabel="Suspend"
          title="Suspend this account?"
          description={`${userLabel(user)} will be signed out everywhere and cannot sign in again until the account is reactivated. This is recorded in the audit log.`}
          confirmLabel="Suspend account"
          onConfirm={async () => {
            const result = await suspendAdminUser(user.id);
            onChanged(
              result.sessions_revoked
                ? `Saved. The server confirmed ${userLabel(result.user)} is suspended and every session was revoked.`
                : `Saved. The server confirmed ${userLabel(result.user)} is suspended. Session revocation could not be confirmed, but a suspended account is refused at sign-in refresh.`,
            );
          }}
        />
      )}
      {user.status === "suspended" && (
        <ConfirmWrite
          triggerLabel="Reactivate"
          title="Reactivate this account?"
          description={`${userLabel(user)} will be able to sign in again from scratch; suspension already revoked its sessions and they are not restored. This is recorded in the audit log.`}
          confirmLabel="Reactivate account"
          onConfirm={async () => {
            const result = await reactivateAdminUser(user.id);
            onChanged(`Saved. The server confirmed ${userLabel(result.user)} is active again.`);
          }}
        />
      )}
      <ConfirmWrite
        triggerLabel="Sign out everywhere"
        title="Sign this account out everywhere?"
        description={`Every session for ${userLabel(user)} will be revoked on all devices. The account stays ${user.status} and can sign in again. This is recorded in the audit log.`}
        confirmLabel="Revoke sessions"
        onConfirm={async () => {
          await signOutAdminUser(user.id);
          onChanged(
            `Saved. The server confirmed every session for ${userLabel(user)} was revoked.`,
          );
        }}
      />
    </span>
  );
}

function usageText(usage: AdminPlatformUserDetail["usage"]): string {
  if (usage.length === 0) return "No usage recorded.";
  return usage.map((row) => `${row.metric.replaceAll("_", " ")}: ${num(row.value)}`).join(" · ");
}

/**
 * Read-only detail for one platform user: identity, workspace
 * memberships with their stored role and status, and usage totals.
 * Usage is recorded per workspace, so the totals cover the workspaces
 * this account is an active member of and are labelled that way —
 * never as the person's own activity. Reloads with the list after a
 * confirmed account write so the two never disagree.
 */
function PlatformUserDetail({
  userId,
  refresh,
  onClose,
}: {
  userId: string;
  refresh: number;
  onClose: () => void;
}) {
  const state = useLoad(
    useCallback(() => {
      void refresh;
      return getAdminUser(userId);
    }, [userId, refresh]),
  );
  return (
    <Panel
      title="User detail"
      summary="One registered account as stored on the server: workspace memberships and recorded usage. Usage is recorded per workspace, so totals cover the workspaces this account is an active member of."
      state={state}
    >
      {(d) => (
        <>
          <p className="text-sm">
            <strong>{userLabel(d.user)}</strong> · platform role {d.user.role} · account{" "}
            {d.user.status} · email {d.user.is_email_verified ? "verified" : "not verified"} · last
            sign-in {when(d.user.last_login_at)} · registered {when(d.user.created_at)}
          </p>
          <p className="text-sm text-muted-foreground">
            {num(d.summary.workspaces)} workspace memberships ({num(d.summary.active_memberships)}{" "}
            active, {num(d.summary.invited_memberships)} invited,{" "}
            {num(d.summary.removed_memberships)} removed), {num(d.summary.owned_workspaces)} owned,{" "}
            {num(d.summary.agents)} agents and {num(d.summary.conversations)} conversations across
            active workspaces.
          </p>
          <p className="text-sm text-muted-foreground">
            Recorded usage across active workspaces: {usageText(d.usage)}
          </p>
          {d.memberships_truncated && (
            <p className="text-sm text-muted-foreground">
              Showing the first {num(d.memberships.length)} of {num(d.memberships_total)}{" "}
              memberships; the counts and usage above cover all of them.
            </p>
          )}
          <Table
            columns={["Workspace", "Membership", "Plan", "Joined", "Workspace usage"]}
            emptyText="This account is not a member of any workspace."
            rows={d.memberships.map((m) => ({
              id: m.organization_id,
              cells: [
                `${m.organization_name} (${m.organization_slug})${m.is_owner ? " · owner" : ""}`,
                `${m.member_role} · ${m.member_status}`,
                m.subscription_status
                  ? `${m.plan ?? "—"} · subscription ${m.subscription_status}`
                  : (m.plan ?? "—"),
                when(m.joined_at ?? m.membership_created_at),
                usageText(m.usage),
              ],
            }))}
          />
          <Button type="button" size="sm" variant="outline" onClick={onClose}>
            Close detail
          </Button>
        </>
      )}
    </Panel>
  );
}

export function AdminLiveUsers() {
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [detailUserId, setDetailUserId] = useState<string | null>(null);
  const state = useLoad(
    useCallback(() => {
      // `refresh` is the reload key after a confirmed account write.
      void refresh;
      return listAdminUsers(USERS_PAGE_SIZE, offset, submittedQuery || undefined);
    }, [offset, submittedQuery, refresh]),
  );
  return (
    <Panel
      title="Platform users"
      summary="Registered accounts as stored on the server, newest first. Open a user detail for workspace memberships and recorded usage. Change a platform role, suspend or reactivate an account, or sign it out everywhere — every change asks for confirmation and is recorded in the audit log. Super administrator accounts are not controlled from the console, and the server never sends credential or token material."
      state={state}
    >
      {(d) => (
        <>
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
              "Detail",
              "Account",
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
                <Button
                  key={`detail-${u.id}`}
                  type="button"
                  size="sm"
                  variant="outline"
                  aria-label={`View detail for ${u.email}`}
                  onClick={() => setDetailUserId(u.id)}
                >
                  View detail
                </Button>,
                <PlatformUserActions
                  key={`actions-${u.role}-${u.status}`}
                  user={u}
                  onChanged={(message) => {
                    setNotice(message);
                    setRefresh((value) => value + 1);
                  }}
                />,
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
          {detailUserId && (
            <PlatformUserDetail
              userId={detailUserId}
              refresh={refresh}
              onClose={() => setDetailUserId(null)}
            />
          )}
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

const TICKET_SLA_LABELS: Record<AdminSupportTicketSlaState, string> = {
  breached: "SLA breached",
  due_soon: "Due soon",
  within_target: "Within target",
  met: "Resolved within target",
  missed: "Resolved after target",
  unknown: "SLA unknown",
};

/**
 * One SLA line for a ticket, from the server-derived state only: the
 * clock being measured (start while new, resolution afterwards), its
 * deadline, and for resolved tickets how long resolution took. The
 * server reports `unknown` when the stored timestamps cannot decide,
 * and the line says so instead of guessing.
 */
function ticketSlaLine(ticket: AdminContactSubmission): string {
  const { sla } = ticket;
  const clock = sla.target === "start" ? "Start" : "Resolution";
  switch (sla.state) {
    case "breached":
      return `${TICKET_SLA_LABELS.breached} — ${clock.toLowerCase()} was due ${when(sla.due_at)}.`;
    case "due_soon":
      return `${TICKET_SLA_LABELS.due_soon} — ${clock.toLowerCase()} by ${when(sla.due_at)}.`;
    case "within_target":
      return `${TICKET_SLA_LABELS.within_target} — ${clock.toLowerCase()} by ${when(sla.due_at)}.`;
    case "met":
    case "missed":
      return sla.age_hours === null
        ? `${TICKET_SLA_LABELS[sla.state]}.`
        : `${TICKET_SLA_LABELS[sla.state]} (${num(sla.age_hours)} hours from receipt).`;
    case "unknown":
      return "SLA unknown — the stored times cannot decide it.";
  }
}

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
 * Reply drafts for one ticket: compose and record a draft, and read
 * the draft history back. Saving a draft sends nothing — the only
 * configured mail sender is the sign-in code identity, and sending
 * customer replies from it needs a support sender decision first —
 * so every draft is labelled "Draft — not sent" and the copy button
 * exists so the text can be sent from the team mailbox. The server
 * records author and time; the list reloads from the server after
 * every confirmed save.
 */
function SupportReplyDrafts({
  ticket,
  adminsById,
  onClose,
}: {
  ticket: AdminContactSubmission;
  adminsById: Map<string, AdminAdministrator>;
  onClose: () => void;
}) {
  const [refresh, setRefresh] = useState(0);
  const [subject, setSubject] = useState(`Re: Your OraOne ${ticket.type} request`);
  const [body, setBody] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState("");
  const [copyFailedId, setCopyFailedId] = useState("");
  const state = useLoad(
    useCallback(() => {
      void refresh;
      return listAdminSupportTicketReplies(ticket.id);
    }, [ticket.id, refresh]),
  );
  const draftReady = subject.trim().length > 0 && body.trim().length > 0;
  const copyDraft = async (draft: AdminSupportTicketReply) => {
    try {
      await navigator.clipboard.writeText(`${draft.subject}\n\n${draft.body}`);
      setCopiedId(draft.id);
      setCopyFailedId("");
    } catch {
      setCopiedId("");
      setCopyFailedId(draft.id);
    }
  };
  return (
    <Panel
      title={`Reply drafts for ${ticket.name}`}
      summary="Drafts recorded in the console for this request, newest first. Saving a draft sends nothing: the platform has no support sender identity yet, so drafts stay labelled not sent and the reply itself is sent from the team mailbox (copy a draft to use it there). Every save asks for confirmation and is recorded in the audit log without the draft text."
      state={state}
    >
      {(d) => (
        <>
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}
          <Table
            columns={["Draft", "Written by", "Recorded", "Status", "Copy"]}
            emptyText="No reply drafts have been recorded for this request yet."
            rows={d.items.map((draft) => ({
              id: draft.id,
              cells: [
                <span key="draft">
                  <strong>{draft.subject}</strong>
                  <span className="block text-sm text-muted-foreground">{draft.body}</span>
                </span>,
                adminLabel(adminsById, draft.author_user_id),
                when(draft.created_at),
                "Draft — not sent",
                <span key="copy" className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    aria-label={`Copy reply draft ${draft.subject}`}
                    onClick={() => void copyDraft(draft)}
                  >
                    Copy reply
                  </Button>
                  {copiedId === draft.id && (
                    <span role="status" className="text-sm">
                      Reply copied.
                    </span>
                  )}
                  {copyFailedId === draft.id && (
                    <span role="alert" className="text-sm">
                      Copy failed — select the draft text to copy it.
                    </span>
                  )}
                </span>,
              ],
            }))}
          />
          <form className="admin-filter" onSubmit={(e) => e.preventDefault()}>
            <label>
              Reply subject{" "}
              <input
                type="text"
                value={subject}
                maxLength={200}
                onChange={(e) => setSubject(e.target.value)}
              />
            </label>
            <label>
              Reply message{" "}
              <textarea
                value={body}
                maxLength={5000}
                rows={6}
                onChange={(e) => setBody(e.target.value)}
                placeholder="Write the reply to record as a draft"
              />
            </label>
            <ConfirmWrite
              triggerLabel="Save draft"
              triggerDisabled={!draftReady}
              title="Save this reply draft?"
              description={`The draft for ${ticket.name} will be recorded in the console with your account and the time. Nothing will be sent — there is no support sender identity yet, so the reply still goes from the team mailbox. This is recorded in the audit log without the draft text.`}
              confirmLabel="Save draft"
              onConfirm={async () => {
                const result = await createAdminSupportTicketReply(
                  ticket.id,
                  subject.trim(),
                  body.trim(),
                );
                setBody("");
                setRefresh((value) => value + 1);
                setNotice(
                  `Saved. The server recorded the draft "${result.reply.subject}" — not sent. Copy it into the team mailbox to send the reply.`,
                );
              }}
            />
          </form>
          <Button type="button" size="sm" variant="outline" onClick={onClose}>
            Close reply drafts
          </Button>
        </>
      )}
    </Panel>
  );
}

/**
 * Support inbox: the public contact/demo/sales submissions stored by
 * POST /api/contact, newest first, with the ticket workflow controls
 * (start / resolve / reopen / assign) over the server-side status and
 * assignment, and the server-derived SLA state per ticket (start
 * within 24 hours of receipt, resolution within 72 hours). Reply
 * drafts can be composed and recorded in the console, but nothing is
 * sent from here — there is no support sender identity yet, so
 * sending still happens from the team's mailbox (the mailto link).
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
  const [slaFilter, setSlaFilter] = useState<"" | AdminSupportTicketSlaState>("");
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [replyTicket, setReplyTicket] = useState<AdminContactSubmission | null>(null);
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
        slaFilter || undefined,
      );
    }, [offset, submittedQuery, type, statusFilter, assigneeFilter, slaFilter, refresh]),
  );
  // Assignee names and the assign/filter options come from the
  // administrator directory, loaded in full so every administrator is
  // pickable however many user accounts exist. If this load fails,
  // assignment is unavailable but status controls still work.
  const adminsState = useLoad(useCallback(() => listAllAdminAdministrators(), []));
  const admins = adminsState.kind === "ready" ? adminsState.data.items : [];
  const adminsById = new Map(admins.map((a) => [a.id, a]));
  const assignableAdmins = admins.filter((a) => a.status === "active");
  const filtered = Boolean(submittedQuery || type || statusFilter || assigneeFilter || slaFilter);
  return (
    <Panel
      title="Support inbox"
      summary="Contact, demo and sales requests sent from the public site, newest first. Start, resolve, reopen and assign requests here; every change asks for confirmation and is recorded in the audit log. Targets: start work within 24 hours of receipt and resolve within 72 hours — each request shows its current target and deadline. Reply drafts can be recorded here, but nothing is sent from the console — there is no support sender identity yet, so sending still happens from the team mailbox."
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
          <p className="text-sm text-muted-foreground">
            SLA:{" "}
            {d.by_sla
              .map((row) => `${num(row.count)} ${TICKET_SLA_LABELS[row.state].toLowerCase()}`)
              .join(" · ")}
            .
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
            <label>
              SLA{" "}
              <select
                value={slaFilter}
                onChange={(e) => {
                  setOffset(0);
                  setSlaFilter(e.target.value as "" | AdminSupportTicketSlaState);
                }}
              >
                <option value="">All SLA states</option>
                {(Object.keys(TICKET_SLA_LABELS) as AdminSupportTicketSlaState[]).map(
                  (slaState) => (
                    <option key={slaState} value={slaState}>
                      {TICKET_SLA_LABELS[slaState]}
                    </option>
                  ),
                )}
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
                  setSlaFilter("");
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
                  <span className="block text-sm text-muted-foreground">{ticketSlaLine(s)}</span>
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
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="min-h-11"
                    aria-label={`Reply drafts for ${s.name}`}
                    onClick={() => setReplyTicket(s)}
                  >
                    Reply drafts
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
          {replyTicket && (
            <SupportReplyDrafts
              key={replyTicket.id}
              ticket={replyTicket}
              adminsById={adminsById}
              onClose={() => setReplyTicket(null)}
            />
          )}
        </>
      )}
    </Panel>
  );
}
