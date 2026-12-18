import { useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  Download,
  Loader2,
  Search,
  Send,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api/client";
import { citationsFromMetadata } from "@/lib/citations";
import {
  assignConversation,
  deleteConversation,
  exportConversation,
  getConversation,
  listConversations,
  listMessages,
  replyToConversation,
  updateConversationStatus,
  type ConversationExportFormat,
  type ConversationSummary,
  type InboxReplyResult,
  type Message,
} from "@/lib/api/inbox";
import {
  LEAD_STATUSES,
  getLeadStats,
  listLeads,
  patchLead,
  updateLeadStatus,
  type Lead,
  type LeadStats,
} from "@/lib/api/leads";
import { listMembers, type TeamMember } from "@/lib/api/team";
import { StudioFrame, useStudioWorkspace } from "./studio";
import { LeadImportDialog } from "./studio-lead-import";
import { ProductGuide } from "./product-guide";
import {
  CitationList,
  EmptyState,
  ErrorNotice,
  ListSkeleton,
  Loading,
  Notice,
  PageHeader,
} from "./studio-ui";
import { importConsentLine } from "@/lib/lead-consent";
import { when } from "@/lib/studio-helpers";

// Plain-language names for the lead statuses the API stores in lowercase.
const LEAD_STATUS_NAME: Record<(typeof LEAD_STATUSES)[number], string> = {
  new: "New",
  contacted: "Contacted",
  qualified: "Qualified",
  won: "Won",
  lost: "Lost",
};

// Channel keys as the API stores them, with the names shown in Studio. A missing channel is the website.
const CHANNEL_LABEL: Record<string, string> = {
  chat: "Website",
  whatsapp: "WhatsApp",
  instagram: "Instagram",
  voice: "Voice",
  sms: "SMS",
  telegram: "Telegram",
  email: "Email",
};
const CHANNEL_FILTERS = [
  "chat",
  "whatsapp",
  "instagram",
  "voice",
  "sms",
  "telegram",
  "email",
] as const;

const CONVERSATION_STATUSES = ["active", "completed", "qualified", "failed", "lost"] as const;

function channelKey(channel: string | null | undefined): string {
  return channel ? channel.toLowerCase() : "chat";
}

function channelLabel(channel: string | null | undefined): string {
  const key = channelKey(channel);
  return CHANNEL_LABEL[key] ?? key.charAt(0).toUpperCase() + key.slice(1);
}

const FIELD_CLASS =
  "w-full min-w-0 rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-sm";

export function InboxPage() {
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [channelFilter, setChannelFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");

  const visibleConversations = (conversations ?? []).filter(
    (c) =>
      (channelFilter === "" || channelKey(c.channel) === channelFilter) &&
      (statusFilter === "" || c.status.toLowerCase() === statusFilter),
  );

  useEffect(() => {
    let cancelled = false;
    setError("");
    // Search runs on the server (title + message text) when a query is submitted.
    const request = listConversations(100, submittedQuery || undefined);
    request
      .then((items) => {
        if (!cancelled) setConversations(Array.isArray(items) ? items : []);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load conversations."));
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey, submittedQuery]);

  const live = conversations !== null && error === "";
  const filtering = channelFilter !== "" || statusFilter !== "" || submittedQuery !== "";

  return (
    <StudioFrame>
      <PageHeader
        title="Conversations"
        description="Conversations with your assistants. Open one to reply as your team, or close it when it is handled."
        live={live}
      />
      <ProductGuide
        whatItDoes="Shows conversations your assistants have had with customers, from every channel. You can search them, filter by channel or status, and reply from the conversation."
        needs={[
          "Each channel you use must be connected. Until it is, its messages will not arrive here.",
          "For website chats, the chat widget must be installed on your website.",
          "WhatsApp, Instagram, SMS, and voice each need their account set up before they can connect.",
        ]}
        terms={[
          { term: "Website", meaning: "Chats from the chat widget on your website." },
          { term: "WhatsApp", meaning: "Messages from customers on WhatsApp." },
          { term: "Instagram", meaning: "Direct messages sent to your Instagram account." },
          {
            term: "Voice",
            meaning: "Conversations from phone calls answered by your voice assistant.",
          },
          { term: "SMS", meaning: "Text messages sent to your business phone number." },
          { term: "Email", meaning: "Conversations that start with an email to your business." },
          { term: "Telegram", meaning: "Messages from Telegram." },
          {
            term: "Connected",
            meaning: "The channel's account is linked and set up for your business.",
          },
        ]}
        termsHeading="Channels and status"
      />
      {error && (
        <div className="mt-4">
          <ErrorNotice
            message={`${error} Check your connection and try again.`}
            onRetry={() => setReloadKey((k) => k + 1)}
          />
        </div>
      )}
      <form
        className="mt-6 flex flex-wrap items-end gap-3"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setSubmittedQuery(query.trim());
        }}
      >
        <div className="grid min-w-0 basis-full gap-1 text-sm sm:max-w-sm sm:flex-1 sm:basis-auto">
          <label htmlFor="inbox-search">Search conversations</label>
          <input
            id="inbox-search"
            type="search"
            className={FIELD_CLASS}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Title or words in a message"
            maxLength={200}
          />
        </div>
        <Button type="submit" variant="outline">
          <Search aria-hidden="true" />
          Search
        </Button>
        <div className="grid gap-1 text-sm">
          <label htmlFor="inbox-channel">Filter by channel</label>
          <select
            id="inbox-channel"
            className={FIELD_CLASS}
            value={channelFilter}
            onChange={(e) => setChannelFilter(e.target.value)}
          >
            <option value="">All channels</option>
            {CHANNEL_FILTERS.map((key) => (
              <option key={key} value={key}>
                {CHANNEL_LABEL[key]}
              </option>
            ))}
          </select>
        </div>
        <div className="grid gap-1 text-sm">
          <label htmlFor="inbox-status">Filter by status</label>
          <select
            id="inbox-status"
            className={FIELD_CLASS}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All statuses</option>
            {CONVERSATION_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </select>
        </div>
        {filtering && (
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setQuery("");
              setSubmittedQuery("");
              setChannelFilter("");
              setStatusFilter("");
            }}
          >
            Clear search and filters
          </Button>
        )}
      </form>
      <div className="mt-8">
        {conversations === null && !error ? (
          <ListSkeleton rows={3} label="Loading conversations…" />
        ) : conversations && conversations.length === 0 && !filtering ? (
          <EmptyState
            title="No conversations yet."
            action={
              <Button asChild variant="outline">
                <Link to="/studio/assistants">Go to assistants</Link>
              </Button>
            }
          >
            Test an assistant in its playground to start one.
          </EmptyState>
        ) : conversations && visibleConversations.length === 0 ? (
          <EmptyState title="No conversations match.">
            Try different search words, or clear the search and filters to see every conversation.
          </EmptyState>
        ) : conversations ? (
          <>
            <p className="mb-3 text-sm text-muted-foreground" role="status">
              {visibleConversations.length} conversation
              {visibleConversations.length === 1 ? "" : "s"}
              {submittedQuery ? ` matching “${submittedQuery}”` : ""}
            </p>
            <ul className="grid grid-cols-1 gap-2" aria-label="Conversations">
              {visibleConversations.map((c) => (
                <li key={c.id}>
                  <Link
                    to="/studio/inbox/$conversationId"
                    params={{ conversationId: c.id }}
                    className="flex items-center gap-4 rounded-xl border border-border bg-card px-4 py-4 outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring shadow-sm"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">
                        {c.title || "Untitled conversation"}
                      </span>
                      <span className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                        <span className="rounded-full bg-muted px-2 py-0.5">
                          {channelLabel(c.channel)}
                        </span>
                        <span className="rounded-full bg-muted px-2 py-0.5 capitalize">
                          {c.status}
                        </span>
                        <time dateTime={c.last_message_at ?? c.updated_at}>
                          {when(c.last_message_at ?? c.updated_at)}
                        </time>
                      </span>
                    </span>
                    <ChevronRight
                      className="size-5 shrink-0 text-muted-foreground"
                      aria-hidden="true"
                    />
                  </Link>
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </div>
    </StudioFrame>
  );
}

type ReplyResult = InboxReplyResult;

/** Honest wording for the delivery outcome the backend reports. Never claims "sent" early. */
export function replyDeliveryMessage(result: ReplyResult): string {
  switch (result.delivery) {
    case "delivered":
      return "Reply added to the conversation. The visitor reads it in the chat thread.";
    case "sent":
      return "Reply sent. The channel provider accepted it.";
    case "not_configured":
      return `Reply saved in this thread, but not sent to the customer. ${result.reason ?? "That channel is not set up for replies yet."}`;
    case "failed":
      return `Reply saved in this thread, but sending failed. ${result.reason ?? "Try again, or contact the customer directly."}`;
    default:
      return "Reply saved in this thread.";
  }
}

export function InboxThreadPage({ conversationId }: { conversationId: string }) {
  const workspace = useStudioWorkspace();
  const navigate = useNavigate();
  const [conversation, setConversation] = useState<ConversationSummary | null | undefined>(
    undefined,
  );
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [error, setError] = useState("");
  const [reply, setReply] = useState("");
  const [sending, setSending] = useState(false);
  const [replyStatus, setReplyStatus] = useState("");
  const [replyError, setReplyError] = useState("");
  const [statusBusy, setStatusBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [exporting, setExporting] = useState<ConversationExportFormat | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [members, setMembers] = useState<TeamMember[] | null>(null);
  const [membersError, setMembersError] = useState("");
  const [assignBusy, setAssignBusy] = useState(false);
  const [assignMessage, setAssignMessage] = useState("");
  const [assignError, setAssignError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setError("");
    Promise.all([getConversation(conversationId), listMessages(conversationId)])
      .then(([found, rows]) => {
        if (cancelled) return;
        setConversation(found);
        setMessages(rows);
      })
      .catch((err) => {
        if (cancelled) return;
        setConversation(null);
        setError(
          err instanceof ApiError && err.status === 404
            ? "This conversation doesn't exist or you don't have access to it."
            : messageOf(err, "Couldn't load this conversation."),
        );
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  // Team members for the assignee picker, loaded once the thread is open.
  useEffect(() => {
    if (!conversation || members !== null) return;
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
  }, [conversation, members]);

  async function changeAssignee(value: string) {
    const userId = value || null;
    if (assignBusy || userId === (conversation?.assigned_to ?? null)) return;
    setAssignBusy(true);
    setAssignMessage("");
    setAssignError("");
    try {
      const updated = await assignConversation(conversationId, userId);
      setConversation((prev) => (prev ? { ...prev, ...updated } : updated));
      const member = members?.find((m) => m.user_id === userId);
      setAssignMessage(
        userId
          ? `Assigned to ${member?.full_name || member?.email || "the selected teammate"}.`
          : "Conversation unassigned.",
      );
    } catch (err) {
      setAssignError(messageOf(err, "The assignment was not changed. Please try again."));
    } finally {
      setAssignBusy(false);
    }
  }

  async function sendReply(e: React.FormEvent) {
    e.preventDefault();
    const text = reply.trim();
    if (!text || sending) return;
    if (!workspace.id) {
      setReplyError("Your workspace is still loading. Wait a moment and try again.");
      return;
    }
    setSending(true);
    setReplyError("");
    setReplyStatus("");
    try {
      const result = await replyToConversation(workspace.id, conversationId, text);
      setMessages((rows) => [
        ...(rows ?? []),
        {
          id: result.message_id,
          conversation_id: conversationId,
          role: "assistant",
          content: text,
          created_at: new Date().toISOString(),
        },
      ]);
      setReply("");
      setReplyStatus(replyDeliveryMessage(result));
    } catch (err) {
      setReplyError(
        messageOf(err, "Your reply was not saved. Check your connection and try again."),
      );
    } finally {
      setSending(false);
    }
  }

  async function setStatus(status: "active" | "completed") {
    if (statusBusy) return;
    setStatusBusy(true);
    setStatusMessage("");
    setReplyError("");
    try {
      const updated = await updateConversationStatus(conversationId, status);
      setConversation(updated);
      setStatusMessage(status === "completed" ? "Conversation closed." : "Conversation reopened.");
    } catch (err) {
      setReplyError(messageOf(err, "The status was not changed. Please try again."));
    } finally {
      setStatusBusy(false);
    }
  }

  async function downloadExport(format: ConversationExportFormat) {
    if (exporting) return;
    setExporting(format);
    setReplyError("");
    try {
      const { blob, filename } = await exportConversation(conversationId, format);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download =
        filename ?? `conversation-${conversationId}.${format === "json" ? "json" : "md"}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setStatusMessage(
        format === "json" ? "Conversation exported as JSON." : "Conversation exported as Markdown.",
      );
    } catch (err) {
      setReplyError(messageOf(err, "The export couldn't be downloaded. Please try again."));
    } finally {
      setExporting(null);
    }
  }

  async function removeConversation() {
    if (deleting) return;
    setDeleting(true);
    setReplyError("");
    try {
      await deleteConversation(conversationId);
      await navigate({ to: "/studio/inbox" });
    } catch (err) {
      setReplyError(messageOf(err, "The conversation was not deleted. Please try again."));
      setDeleting(false);
      setConfirmDelete(false);
    }
  }

  const closed = conversation?.status?.toLowerCase() === "completed";
  return (
    <StudioFrame>
      <Link
        to="/studio/inbox"
        className="inline-flex items-center gap-1 rounded-md text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Conversations
      </Link>
      {conversation === undefined && !error ? (
        <div className="mt-6">
          <Loading label="Loading conversation…" />
        </div>
      ) : (
        <>
          <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h1 className="break-words text-2xl font-semibold tracking-tight sm:text-3xl">
                {conversation?.title || "Conversation"}
              </h1>
              {conversation && (
                <p className="mt-1 flex flex-wrap gap-2 text-sm text-muted-foreground">
                  <span className="rounded-full bg-muted px-2 py-0.5">
                    {channelLabel(conversation.channel)}
                  </span>
                  <span className="rounded-full bg-muted px-2 py-0.5 capitalize">
                    {conversation.status}
                  </span>
                  <span>Started {when(conversation.created_at)}</span>
                </p>
              )}
            </div>
            {conversation && (
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={statusBusy}
                  onClick={() => setStatus(closed ? "active" : "completed")}
                >
                  {statusBusy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                  {closed ? "Reopen conversation" : "Close conversation"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={exporting !== null}
                  onClick={() => downloadExport("markdown")}
                >
                  {exporting === "markdown" ? (
                    <Loader2 className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Download aria-hidden="true" />
                  )}
                  Export Markdown
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={exporting !== null}
                  onClick={() => downloadExport("json")}
                >
                  {exporting === "json" ? (
                    <Loader2 className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Download aria-hidden="true" />
                  )}
                  Export JSON
                </Button>
                {confirmDelete ? (
                  <>
                    <Button
                      type="button"
                      variant="destructive"
                      disabled={deleting}
                      onClick={removeConversation}
                    >
                      {deleting ? "Deleting…" : "Confirm delete"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={deleting}
                      onClick={() => setConfirmDelete(false)}
                    >
                      Cancel
                    </Button>
                  </>
                ) : (
                  <Button type="button" variant="outline" onClick={() => setConfirmDelete(true)}>
                    <Trash2 aria-hidden="true" />
                    Delete conversation
                  </Button>
                )}
              </div>
            )}
          </div>
          {statusMessage && (
            <p className="mt-3 text-sm" role="status">
              {statusMessage}
            </p>
          )}
          {error && (
            <div className="mt-4">
              <Notice kind="error">{error}</Notice>
            </div>
          )}
          {messages && (
            <ol className="mt-6 grid gap-3" aria-label="Messages">
              {messages.length === 0 && <li className="text-muted-foreground">No messages yet.</li>}
              {messages.map((m) => (
                <li
                  key={m.id}
                  className={`max-w-[85%] whitespace-pre-wrap rounded-lg px-3 py-2 ${m.role === "user" ? "ml-auto bg-primary text-primary-foreground" : "bg-muted"}`}
                >
                  <span className="block text-sm opacity-75">
                    {m.role === "user" ? "Visitor" : "Assistant / team"} · {when(m.created_at)}
                  </span>
                  {m.content}
                  <CitationList citations={citationsFromMetadata(m.metadata)} />
                </li>
              ))}
            </ol>
          )}
          {conversation && (
            <section
              aria-label="Conversation assignment"
              className="mt-6 grid gap-2 rounded-xl border border-border bg-card p-5 shadow-sm"
            >
              <label htmlFor="conversation-assignee" className="text-base font-semibold">
                Assigned to
              </label>
              <p className="text-sm text-muted-foreground">
                Choose who is responsible for following up this conversation. The assignment is
                saved on the conversation; it does not change who can open this thread.
              </p>
              {members && members.length > 0 ? (
                <select
                  id="conversation-assignee"
                  className={FIELD_CLASS}
                  value={conversation.assigned_to ?? ""}
                  disabled={assignBusy}
                  onChange={(e) => changeAssignee(e.target.value)}
                >
                  <option value="">Not assigned</option>
                  {conversation.assigned_to &&
                  !members.some(
                    (m) => m.user_id === conversation.assigned_to && m.status === "active",
                  ) ? (
                    <option value={conversation.assigned_to}>
                      Current assignee (not in the active team list)
                    </option>
                  ) : null}
                  {members
                    .filter((m) => m.status === "active")
                    .map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.full_name || m.email}
                        {m.is_you ? " (you)" : ""}
                      </option>
                    ))}
                </select>
              ) : (
                <p className="text-sm text-muted-foreground" role="status">
                  {membersError
                    ? `${membersError} Assignment is unavailable right now.${
                        conversation.assigned_to
                          ? " This conversation is currently assigned to a teammate."
                          : ""
                      }`
                    : "Loading team members…"}
                </p>
              )}
              {assignBusy && (
                <p role="status" className="text-sm">
                  Saving assignment…
                </p>
              )}
              {assignMessage && (
                <p role="status" className="text-sm">
                  {assignMessage}
                </p>
              )}
              {assignError && (
                <p role="alert" className="text-sm font-medium text-destructive">
                  {assignError}
                </p>
              )}
            </section>
          )}
          {conversation && (
            <form
              onSubmit={sendReply}
              className="mt-6 grid gap-2 rounded-xl border border-border bg-card p-5 shadow-sm"
            >
              <label htmlFor="inbox-reply" className="text-base font-semibold">
                Reply as your team
              </label>
              <p className="text-sm text-muted-foreground">
                The reply is saved in this thread first. Website visitors read it in the chat; other
                channels are sent only when that channel is set up, and the result below says
                exactly what happened.
              </p>
              <textarea
                id="inbox-reply"
                rows={4}
                maxLength={4000}
                className={`${FIELD_CLASS} text-base`}
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                placeholder="Write a helpful reply…"
                aria-describedby="inbox-reply-count"
              />
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span id="inbox-reply-count" className="text-xs text-muted-foreground">
                  {reply.length}/4000
                </span>
                <Button type="submit" disabled={sending || !reply.trim()}>
                  {sending ? (
                    <Loader2 className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Send aria-hidden="true" />
                  )}
                  Send reply
                </Button>
              </div>
              {replyStatus && (
                <p role="status" className="text-sm">
                  {replyStatus}
                </p>
              )}
              {replyError && (
                <p role="alert" className="text-sm font-medium text-destructive">
                  {replyError}
                </p>
              )}
            </form>
          )}
        </>
      )}
    </StudioFrame>
  );
}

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
        // The API stores an assignee id; clearing needs an explicit null,
        // which the update schema accepts as "leave unchanged", so only
        // send a chosen member. Unassigning is not offered until the API
        // can express it.
        ...(assignedTo ? { assigned_to: assignedTo } : {}),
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
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [importOpen, setImportOpen] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [members, setMembers] = useState<TeamMember[] | null>(null);
  const [membersError, setMembersError] = useState("");

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    setError("");
    Promise.all([getLeadStats(workspace.id), listLeads(workspace.id, statusFilter || undefined)])
      .then(([s, rows]) => {
        if (cancelled) return;
        setStats(s);
        setLeads(rows as LeadFull[]);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load leads."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, statusFilter, reloadKey]);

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
      setLeads(
        (rows) => rows?.map((r) => (r.id === updated.id ? { ...r, ...updated } : r)) ?? rows,
      );
    } catch (err) {
      setError(messageOf(err, "Couldn't update this lead. Your change was not saved."));
    } finally {
      setSavingId(null);
    }
  }

  const term = search.trim().toLowerCase();
  const visibleLeads = (leads ?? []).filter(
    (lead) =>
      term === "" ||
      [lead.name, lead.email, lead.phone, lead.company, lead.intent]
        .filter(Boolean)
        .some((value) => (value as string).toLowerCase().includes(term)),
  );
  const live = leads !== null && error === "";

  return (
    <StudioFrame>
      <PageHeader
        title="Leads"
        description="Contacts captured by your assistants. Open a lead for contact details, notes and assignment."
        live={live}
        action={
          workspace.id ? (
            <Button variant="outline" onClick={() => setImportOpen(true)}>
              Import contacts
            </Button>
          ) : undefined
        }
      />
      <ProductGuide
        whatItDoes="Lists the contacts your assistants captured and lets you update each lead's status. You can also import contacts from a CSV or Excel file."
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
            meaning: "This phone number or email is already in your leads, so the row is skipped.",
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
      {workspace.id && (
        <div className="mt-6 flex flex-wrap items-end gap-3">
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
            Leads appear here when a visitor shares their contact details with an assistant. You can
            also import a CSV or Excel file.
          </EmptyState>
        ) : leads && visibleLeads.length === 0 ? (
          <EmptyState title="No leads match your search.">
            Try a different name, email, phone or company.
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
                              rows?.map((r) => (r.id === updated.id ? { ...r, ...updated } : r)) ??
                              rows,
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
    </StudioFrame>
  );
}
