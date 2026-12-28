import { useEffect, useState } from "react";
import { ChevronDown, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  LEAD_STATUSES,
  exportLeadsCsv,
  getLeadStats,
  listLeadFollowUps,
  listLeads,
  patchLead,
  updateLeadStatus,
  type Lead,
  type LeadStats,
} from "@/lib/api/leads";
import { listMembers, type TeamMember } from "@/lib/api/team";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { GrowthCard, GrowthChip, GrowthPage } from "./studio-growth-ui";
import { Link } from "@tanstack/react-router";
import { LeadImportDialog } from "./studio-lead-import";
import { FollowUpBadge } from "./studio-lead-followup";
import { ProductGuide } from "./product-guide";
import { EmptyState, ErrorNotice, ListSkeleton, Notice, PageHeader } from "./studio-ui";
import { importConsentLine } from "@/lib/lead-consent";
import { when } from "@/lib/studio-helpers";
import { FIELD_CLASS, LEAD_STATUS_NAME } from "./studio-live-shared";

type LeadFull = Lead;

function LeadDetail({
  lead,
  members,
  membersError,
  onSaved,
}: {
  lead: LeadFull;
  members: TeamMember[] | null;
  membersError: string;
  onSaved: (lead: LeadFull) => void;
}) {
  const workspace = useStudioWorkspace();
  const [notes, setNotes] = useState(lead.notes ?? "");
  const [temperature, setTemperature] = useState(lead.temperature?.toLowerCase() || "warm");
  const [assignedTo, setAssignedTo] = useState(lead.assigned_to ?? "");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const consent = importConsentLine({
    consent_source: lead.consent_source,
    consent_note: lead.consent_note,
  });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!workspace.id || busy) return;
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const updated = await patchLead(workspace.id, lead.id, {
        notes: notes.trim(),
        temperature,
        // Explicit null unassigns; a chosen member id assigns.
        assigned_to: assignedTo || null,
      });
      onSaved(updated);
      setMessage("Lead details saved.");
    } catch (err) {
      setError(messageOf(err, "Couldn't save this lead. Your changes were not saved."));
    } finally {
      setBusy(false);
    }
  }

  const facts: [string, React.ReactNode][] = [
    ["Name", lead.name || "No name given"],
    [
      "Email",
      lead.email ? (
        <a className="break-all underline" href={`mailto:${lead.email}`}>
          {lead.email}
        </a>
      ) : (
        "—"
      ),
    ],
    [
      "Phone",
      lead.phone ? (
        <a className="underline" href={`tel:${lead.phone}`}>
          {lead.phone}
        </a>
      ) : (
        "—"
      ),
    ],
    ["Company", lead.company || "—"],
    ["Intent", lead.intent || "—"],
    ["Source", lead.source || "—"],
    ["Score", String(lead.score)],
    ...(lead.next_follow_up_at
      ? ([["Next follow-up", when(lead.next_follow_up_at)]] as [string, React.ReactNode][])
      : []),
    ["Captured", when(lead.created_at)],
    ["Last updated", when(lead.updated_at)],
  ];
  return (
    <div className="grid gap-4 border-t border-border pt-4">
      <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
        {facts.map(([label, value]) => (
          <div key={label} className="flex flex-wrap gap-x-2">
            <dt className="font-medium text-muted-foreground">{label}:</dt>
            <dd className="min-w-0 break-words">{value}</dd>
          </div>
        ))}
      </dl>
      {lead.message && (
        <div>
          <h4 className="text-sm font-semibold">What they said</h4>
          <p className="mt-1 whitespace-pre-wrap rounded-lg bg-muted px-3 py-2 text-sm">
            {lead.message}
          </p>
        </div>
      )}
      {consent ? (
        <p className="text-xs text-muted-foreground">
          Consent {consent.value}. {consent.note}
          {lead.consent_recorded_at ? ` Recorded ${when(lead.consent_recorded_at)}.` : ""}
        </p>
      ) : null}
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
        <div className="grid gap-1 text-sm">
          <label htmlFor={`lead-temp-${lead.id}`}>Temperature</label>
          <select
            id={`lead-temp-${lead.id}`}
            className={FIELD_CLASS}
            value={temperature}
            onChange={(e) => setTemperature(e.target.value)}
          >
            <option value="hot">Hot</option>
            <option value="warm">Warm</option>
            <option value="cold">Cold</option>
          </select>
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor={`lead-assign-${lead.id}`}>Assigned to</label>
          {members && members.length > 0 ? (
            <select
              id={`lead-assign-${lead.id}`}
              className={FIELD_CLASS}
              value={assignedTo}
              onChange={(e) => setAssignedTo(e.target.value)}
            >
              <option value="">Not assigned</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.full_name || m.email}
                  {m.is_you ? " (you)" : ""}
                </option>
              ))}
            </select>
          ) : (
            <p className="text-muted-foreground" role="status">
              {membersError
                ? `${membersError} Assignment is unavailable right now.`
                : "Loading team members…"}
            </p>
          )}
        </div>
        <div className="grid gap-1 text-sm sm:col-span-2">
          <label htmlFor={`lead-notes-${lead.id}`}>Notes</label>
          <textarea
            id={`lead-notes-${lead.id}`}
            rows={3}
            maxLength={4000}
            className={`${FIELD_CLASS} text-base`}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Follow-up context for your team…"
          />
        </div>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <Button type="submit" size="sm" disabled={busy}>
            {busy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
            Save lead details
          </Button>
          {message && (
            <span role="status" className="text-sm">
              {message}
            </span>
          )}
          {error && (
            <span role="alert" className="text-sm font-medium text-destructive">
              {error}
            </span>
          )}
        </div>
      </form>
    </div>
  );
}

export function LeadsPage() {
  const workspace = useStudioWorkspace();
  const [leads, setLeads] = useState<LeadFull[] | null>(null);
  const [stats, setStats] = useState<LeadStats | null>(null);
  const [view, setView] = useState<"all" | "due">("all");
  const [dueCount, setDueCount] = useState<number | null>(null);
  const [dueError, setDueError] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [importOpen, setImportOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportMessage, setExportMessage] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [members, setMembers] = useState<TeamMember[] | null>(null);
  const [membersError, setMembersError] = useState("");

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    const projectId = workspace.id;
    // The follow-ups queue is its own read: in the due view it is the
    // list itself; in the all view it only feeds the due badge, so a
    // failure there must not hide the leads that did load.
    const dueQueue = listLeadFollowUps(projectId, true).then(
      (rows) => ({ rows, error: "" }),
      (err: unknown) => ({
        rows: null,
        error: messageOf(err, "Couldn't load follow-ups due."),
      }),
    );
    const list =
      view === "due"
        ? dueQueue.then(({ rows, error: dueErr }) => {
            if (rows === null) throw new Error(dueErr);
            return rows;
          })
        : listLeads(projectId, statusFilter || undefined);
    Promise.all([getLeadStats(projectId), list, dueQueue])
      .then(([s, rows, due]) => {
        if (cancelled) return;
        setStats(s);
        setLeads(rows as LeadFull[]);
        setDueCount(due.rows === null ? null : due.rows.length);
        setDueError(view === "due" ? "" : due.error);
        setError("");
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error && view === "due"
              ? err.message
              : messageOf(err, "Couldn't load leads."),
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, statusFilter, view, reloadKey]);

  useEffect(() => {
    if (!openId || members !== null) return;
    let cancelled = false;
    listMembers()
      .then((res) => {
        if (!cancelled) setMembers(res.items);
      })
      .catch((err) => {
        if (!cancelled) {
          setMembers([]);
          setMembersError(messageOf(err, "Team members couldn't be loaded."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [openId, members]);

  async function changeStatus(lead: Lead, status: string) {
    if (!workspace.id || status === lead.status.toLowerCase()) return;
    setSavingId(lead.id);
    setError("");
    try {
      const updated = await updateLeadStatus(workspace.id, lead.id, status);
      const closed = status === "won" || status === "lost";
      setLeads((rows) => {
        if (!rows) return rows;
        // A closed lead leaves the follow-ups due queue at once.
        if (view === "due" && closed) return rows.filter((r) => r.id !== updated.id);
        return rows.map((r) => (r.id === updated.id ? { ...r, ...updated } : r));
      });
      if (closed && lead.follow_up_due) {
        setDueCount((count) => (count === null ? count : Math.max(0, count - 1)));
      }
    } catch (err) {
      setError(messageOf(err, "Couldn't update this lead. Your change was not saved."));
    } finally {
      setSavingId(null);
    }
  }

  async function downloadExport() {
    if (!workspace.id || exporting) return;
    setExporting(true);
    setExportMessage("");
    setError("");
    try {
      const { blob, filename } = await exportLeadsCsv(workspace.id, statusFilter || undefined);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename ?? "oraone-leads.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setExportMessage(
        statusFilter
          ? `Leads with status "${statusFilter}" downloaded as a CSV file. It opens in Excel or Google Sheets.`
          : "All leads downloaded as a CSV file. It opens in Excel or Google Sheets.",
      );
    } catch (err) {
      setError(messageOf(err, "The export couldn't be downloaded. Please try again."));
    } finally {
      setExporting(false);
    }
  }

  const term = search.trim().toLowerCase();
  const visibleLeads = (leads ?? []).filter(
    (lead) =>
      // The follow-ups endpoint has no status filter; apply it here.
      (view !== "due" || statusFilter === "" || lead.status.toLowerCase() === statusFilter) &&
      (term === "" ||
        [lead.name, lead.email, lead.phone, lead.company, lead.intent]
          .filter(Boolean)
          .some((value) => (value as string).toLowerCase().includes(term))),
  );
  const live = leads !== null && error === "";

  return (
    <StudioFrame>
      <GrowthPage>
        <PageHeader
          title="Leads"
          description="Every enquiry captured, ready to follow up. Open a lead for contact details, notes and the next step."
          live={live}
          action={
            workspace.id ? (
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => setImportOpen(true)}>
                  Import contacts
                </Button>
                <Button variant="outline" onClick={downloadExport} disabled={exporting}>
                  {exporting ? "Preparing download…" : "Export CSV"}
                </Button>
              </div>
            ) : undefined
          }
        />
        {exportMessage && (
          <div className="mt-4">
            <Notice>{exportMessage}</Notice>
          </div>
        )}
        <ProductGuide
          whatItDoes="Lists the contacts your assistants captured and lets you update each lead's status. You can import contacts from a CSV or Excel file, and download your leads as a CSV file any time — your leads are yours to take with you."
          needs={[
            "A .csv or .xlsx file of up to 5,000 rows and 5 MB. Macro-enabled .xlsm files are not accepted.",
            "Columns named Name, Phone, Email, Company, Notes, and an optional Consent column (yes, no, or blank).",
            "Each contact needs a phone number or an email address.",
          ]}
          terms={[
            {
              term: "Preview",
              meaning:
                "Nothing is saved until you confirm. The preview shows what would be saved and what would be skipped.",
            },
            {
              term: "Ready to save",
              meaning: "Valid contacts. Only these are saved when you confirm.",
            },
            {
              term: "Already leads",
              meaning:
                "This phone number or email is already in your leads, so the row is skipped.",
            },
            {
              term: "Repeated in file",
              meaning:
                "The same phone number or email appears earlier in the file, so this repeat is skipped.",
            },
            {
              term: "Needs fixing",
              meaning: "This row is missing details or has a problem, so it is skipped.",
            },
          ]}
          termsHeading="Import terms"
        />
        {workspace.id && (
          <LeadImportDialog
            projectId={workspace.id}
            open={importOpen}
            onOpenChange={setImportOpen}
            onImported={() => setReloadKey((k) => k + 1)}
          />
        )}
        {workspace.error && (
          <div className="mt-4">
            <Notice kind="error">{workspace.error}</Notice>
          </div>
        )}
        {error && (
          <div className="mt-4">
            <ErrorNotice
              message={error}
              onRetry={workspace.id ? () => setReloadKey((k) => k + 1) : undefined}
            />
          </div>
        )}
        {workspace.loaded && !workspace.id && !workspace.error && (
          <p className="mt-6 text-muted-foreground">Create a workspace to start capturing leads.</p>
        )}
        <GrowthCard className="!bg-[#E3F0EC]">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <GrowthChip kind="live">Website chat live today</GrowthChip>
              <p className="mt-2 font-semibold">Follow up fast, then bring them back</p>
              <p className="text-sm text-[#5C665F]">
                New leads need a reply first. After a visit, ask for a review and reward repeat
                customers from Retention &amp; loyalty. WhatsApp follow-ups are coming soon.
              </p>
            </div>
            <Link
              to="/studio/marketing"
              className="inline-flex min-h-11 items-center rounded-[10px] bg-[#0F5C54] px-4 text-sm font-semibold text-white hover:bg-[#0B4741]"
            >
              Retention &amp; loyalty
            </Link>
          </div>
        </GrowthCard>
        {stats && (
          <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Lead totals">
            {(
              [
                ["Total", stats.total],
                ["New", stats.new],
                ["Qualified", stats.qualified],
                ["Won", stats.won],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="rounded-lg border border-border bg-card p-4 shadow-sm">
                <dt className="text-sm text-muted-foreground">{label}</dt>
                <dd className="mt-1 text-2xl font-semibold">{value}</dd>
              </div>
            ))}
          </dl>
        )}
        {workspace.id && dueError && view === "all" && (
          <div className="mt-4">
            <ErrorNotice message={dueError} onRetry={() => setReloadKey((k) => k + 1)} />
          </div>
        )}
        {workspace.id && (
          <div
            className="mt-6 flex flex-wrap items-center gap-2"
            role="group"
            aria-label="Lead view"
          >
            {(
              [
                ["all", "All leads"],
                ["due", "Follow-ups due"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-pressed={view === key}
                onClick={() => setView(key)}
                className={`inline-flex min-h-11 items-center gap-2 rounded-full border px-4 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54] ${
                  view === key
                    ? "border-[#0F5C54] bg-[#0F5C54] text-white"
                    : "border-[#E7E0D4] bg-white text-[#1C2420] hover:bg-[#FAF7F2]"
                }`}
              >
                {label}
                {key === "due" && dueCount !== null && (
                  <span
                    aria-label={`${dueCount}${dueCount >= 500 ? " or more" : ""} follow-ups due`}
                    className={`inline-flex min-w-6 items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-bold ${
                      dueCount > 0
                        ? "bg-[#E8A33D] text-[#1C2420]"
                        : view === key
                          ? "bg-white/25 text-white"
                          : "bg-[#E3F0EC] text-[#0F5C54]"
                    }`}
                  >
                    {dueCount >= 500 ? "500+" : dueCount}
                  </span>
                )}
              </button>
            ))}
            {view === "due" && (
              <p className="text-sm text-[#5C665F]">
                Most urgent first. This list only shows who to contact — it never messages anyone.
              </p>
            )}
          </div>
        )}
        {workspace.id && (
          <div className="mt-4 flex flex-wrap items-end gap-3">
            <div className="grid min-w-0 basis-full gap-1 text-sm sm:max-w-sm sm:flex-1 sm:basis-auto">
              <label htmlFor="lead-search">Search leads</label>
              <input
                id="lead-search"
                type="search"
                className={FIELD_CLASS}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Name, email, phone or company"
              />
            </div>
            <div className="grid gap-1 text-sm">
              <label htmlFor="lead-status">Filter by status</label>
              <select
                id="lead-status"
                className={FIELD_CLASS}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">All statuses</option>
                {LEAD_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {LEAD_STATUS_NAME[s]}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}
        <div className="mt-6">
          {leads === null && !error && workspace.id ? (
            <ListSkeleton rows={3} label="Loading leads…" />
          ) : leads && leads.length === 0 && view === "due" ? (
            <EmptyState
              title="No follow-ups due."
              action={
                <Button variant="outline" onClick={() => setView("all")}>
                  View all leads
                </Button>
              }
            >
              Every open lead has been contacted in time. New follow-ups appear here when their time
              arrives.
            </EmptyState>
          ) : leads && leads.length === 0 ? (
            <EmptyState
              title="No leads yet."
              action={
                workspace.id ? (
                  <Button variant="outline" onClick={() => setImportOpen(true)}>
                    Import contacts
                  </Button>
                ) : undefined
              }
            >
              Leads appear here when a visitor shares their contact details with an assistant. You
              can also import a CSV or Excel file.
            </EmptyState>
          ) : leads && visibleLeads.length === 0 ? (
            <EmptyState
              title={
                view === "due"
                  ? "No follow-ups due match your filters."
                  : "No leads match your search."
              }
            >
              Try a different name, email, phone or company, or clear the status filter.
            </EmptyState>
          ) : leads ? (
            <ul className="grid gap-3" aria-label="Leads">
              {visibleLeads.map((lead) => {
                const statusKey = lead.status.toLowerCase() as (typeof LEAD_STATUSES)[number];
                const who = lead.name || lead.email || "this lead";
                const consent = importConsentLine({
                  consent_source: lead.consent_source,
                  consent_note: lead.consent_note,
                });
                const open = openId === lead.id;
                return (
                  <li
                    key={lead.id}
                    className="grid gap-3 rounded-xl border border-border bg-card p-4 shadow-sm"
                  >
                    <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                      <div className="min-w-0">
                        <p className="truncate font-medium">{lead.name || "No name given"}</p>
                        <p className="truncate text-sm text-muted-foreground">
                          {[lead.email, lead.company].filter(Boolean).join(" · ") ||
                            "No contact details"}
                        </p>
                        <p className="mt-1 text-sm text-muted-foreground">
                          Score {lead.score} · {lead.temperature} · Captured {when(lead.created_at)}
                        </p>
                        <p className="mt-2">
                          <FollowUpBadge lead={lead} />
                        </p>
                        {consent ? (
                          <p className="mt-1 text-xs text-muted-foreground">
                            Consent {consent.value}. {consent.note}
                          </p>
                        ) : null}
                      </div>
                      <div className="flex flex-wrap items-end gap-3">
                        <div className="grid gap-1 text-sm">
                          <label htmlFor={`status-${lead.id}`} className="text-muted-foreground">
                            Status for {who}
                          </label>
                          <select
                            id={`status-${lead.id}`}
                            className={`${FIELD_CLASS} sm:w-44`}
                            value={statusKey}
                            disabled={savingId === lead.id}
                            onChange={(e) => changeStatus(lead, e.target.value)}
                          >
                            {LEAD_STATUSES.map((s) => (
                              <option key={s} value={s}>
                                {LEAD_STATUS_NAME[s]}
                              </option>
                            ))}
                          </select>
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          aria-expanded={open}
                          aria-controls={`lead-detail-${lead.id}`}
                          onClick={() => setOpenId(open ? null : lead.id)}
                        >
                          {open ? "Hide details" : "View details"}
                          <ChevronDown
                            className={`transition-transform ${open ? "rotate-180" : ""}`}
                            aria-hidden="true"
                          />
                        </Button>
                      </div>
                    </div>
                    {open && (
                      <div id={`lead-detail-${lead.id}`}>
                        <LeadDetail
                          lead={lead}
                          members={members}
                          membersError={membersError}
                          onSaved={(updated) =>
                            setLeads(
                              (rows) =>
                                rows?.map((r) =>
                                  r.id === updated.id ? { ...r, ...updated } : r,
                                ) ?? rows,
                            )
                          }
                        />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>
      </GrowthPage>
    </StudioFrame>
  );
}
