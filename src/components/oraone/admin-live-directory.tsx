import { useCallback, useState } from "react";
import { listAdminContactSubmissions, listAdminUsers } from "@/lib/api/admin";
import { Button } from "@/components/ui/button";
import { Panel, Table } from "./admin-live-shared";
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

/**
 * Support inbox: the public contact/demo/sales submissions stored by
 * POST /api/contact, newest first. Ticket status and assignment are
 * tracked on the server; this page does not offer those controls yet,
 * and replying happens from the team's mailbox (the mailto link).
 */
export function AdminLiveSupport() {
  const [copiedId, setCopiedId] = useState("");
  const [copyFailedId, setCopyFailedId] = useState("");
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [type, setType] = useState("");
  const state = useLoad(
    useCallback(
      () =>
        listAdminContactSubmissions(
          SUPPORT_PAGE_SIZE,
          offset,
          submittedQuery || undefined,
          type || undefined,
        ),
      [offset, submittedQuery, type],
    ),
  );
  return (
    <Panel
      title="Support inbox"
      summary="Contact, demo and sales requests sent from the public site, newest first. Ticket status and assignment are tracked on the server, but the controls are not on this page yet: reply from the team mailbox."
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
            <Button type="submit" size="sm" variant="outline">
              Search
            </Button>
            {(submittedQuery || type) && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQuery("");
                  setOffset(0);
                  setSubmittedQuery("");
                  setType("");
                }}
              >
                Clear
              </Button>
            )}
          </form>
          <Table
            columns={["Received", "Type", "From", "Message", "Reply"]}
            emptyText={
              submittedQuery || type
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
