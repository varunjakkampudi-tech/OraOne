import { useEffect, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft, Download, Loader2, Send, Trash2 } from "lucide-react";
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
  type Message,
} from "@/lib/api/inbox";
import { listMembers, type TeamMember } from "@/lib/api/team";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { replyDeliveryMessage } from "@/lib/reply-delivery";
import { QUICK_REPLIES, REPLY_MAX_LENGTH, applyQuickReply } from "@/lib/quick-replies";
import { StudioFrame } from "./studio";
import { CitationList, Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { OraCore } from "./studio-core";
import { FIELD_CLASS, channelLabel } from "./studio-live-shared";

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
  // Left pane of the desktop three-pane inbox: the recent conversation list,
  // so switching threads never needs a trip back to the inbox index. A failed
  // list read only empties that pane; the open thread keeps working.
  const [siblings, setSiblings] = useState<ConversationSummary[] | null>(null);
  const [siblingsFailed, setSiblingsFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve(listConversations(50))
      .then((items) => {
        if (!cancelled) setSiblings(Array.isArray(items) ? items : []);
      })
      .catch(() => {
        if (!cancelled) {
          setSiblings([]);
          setSiblingsFailed(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getConversation(conversationId), listMessages(conversationId)])
      .then(([found, rows]) => {
        if (cancelled) return;
        setConversation(found);
        setMessages(rows);
        setError("");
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
  const paneList =
    siblings && conversation && !siblings.some((c) => c.id === conversation.id)
      ? [conversation, ...siblings]
      : (siblings ?? []);
  return (
    <StudioFrame>
      <OraCore>
        <Link
          to="/studio/inbox"
          className="inline-flex min-h-11 items-center gap-1 rounded-md text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring xl:hidden"
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
          Conversations
        </Link>
        {conversation === undefined && !error ? (
          <div className="mt-6">
            <Loading label="Loading conversation…" />
          </div>
        ) : (
          <div className="mt-2 grid min-w-0 items-start gap-5 xl:grid-cols-[16rem_minmax(0,1fr)_17rem]">
            {/* Pane 1 (desktop): recent conversations, current one marked. */}
            <nav
              aria-label="Conversations"
              className="hidden min-w-0 rounded-xl border border-border bg-card shadow-sm xl:block"
            >
              <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
                <h2 className="text-sm font-semibold tracking-tight">Conversations</h2>
                <Link
                  to="/studio/inbox"
                  activeOptions={{ exact: true }}
                  className="inline-flex min-h-11 items-center rounded-md px-1 text-sm font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                >
                  View all
                </Link>
              </div>
              {siblings === null ? (
                <p className="px-4 py-4 text-sm text-muted-foreground" role="status">
                  Loading conversations…
                </p>
              ) : paneList.length === 0 ? (
                <p className="px-4 py-4 text-sm text-muted-foreground">
                  No other conversations yet.
                </p>
              ) : (
                <>
                  {siblingsFailed && (
                    <p className="px-4 pt-3 text-sm text-muted-foreground">
                      The conversation list couldn't be loaded. This thread still works.
                    </p>
                  )}
                  <ul className="max-h-[calc(100dvh-12rem)] overflow-y-auto py-1">
                    {paneList.map((c) => {
                      const current = c.id === conversationId;
                      const needsReply = ["active", "open"].includes(c.status.toLowerCase());
                      return (
                        <li key={c.id}>
                          <Link
                            to="/studio/inbox/$conversationId"
                            params={{ conversationId: c.id }}
                            aria-current={current ? "page" : undefined}
                            className={`flex min-h-11 min-w-0 flex-col justify-center gap-0.5 border-l-4 px-3 py-2.5 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring ${
                              current
                                ? "border-l-(--marigold) bg-accent"
                                : "border-l-transparent hover:bg-accent/60"
                            }`}
                          >
                            <span className="flex min-w-0 items-center gap-2">
                              {needsReply && (
                                <span
                                  className="size-2 shrink-0 rounded-full bg-(--marigold)"
                                  aria-hidden="true"
                                />
                              )}
                              <span
                                className={`min-w-0 truncate text-sm ${current ? "font-semibold" : "font-medium"}`}
                              >
                                {c.title || "Untitled conversation"}
                              </span>
                            </span>
                            <span className="truncate text-xs text-muted-foreground">
                              {channelLabel(c.channel)} · {c.status} ·{" "}
                              {when(c.last_message_at ?? c.updated_at)}
                            </span>
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </>
              )}
            </nav>

            {/* Pane 2: the thread itself and the reply box. */}
            <section aria-label="Conversation thread" className="min-w-0">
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
                  {messages.length === 0 && (
                    <li className="text-muted-foreground">No messages yet.</li>
                  )}
                  {messages.map((m) => (
                    <li
                      key={m.id}
                      className={`max-w-[85%] min-w-0 break-words whitespace-pre-wrap rounded-lg px-3 py-2 ${m.role === "user" ? "ml-auto bg-primary text-primary-foreground" : "bg-muted"}`}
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
                <form
                  onSubmit={sendReply}
                  className="mt-6 grid gap-2 rounded-xl border border-border bg-card p-5 shadow-sm"
                >
                  <label htmlFor="inbox-reply" className="text-base font-semibold">
                    Reply as your team
                  </label>
                  <p className="text-sm text-muted-foreground">
                    The reply is saved in this thread first. Website visitors read it in the chat;
                    other channels are sent only when that channel is set up, and the result below
                    says exactly what happened.
                  </p>
                  <div className="flex flex-wrap gap-2" role="group" aria-label="Quick replies">
                    {QUICK_REPLIES.map((quick) => (
                      <button
                        key={quick.id}
                        type="button"
                        className="min-h-11 rounded-full border border-border bg-background px-3 text-sm font-medium hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                        onClick={() => setReply((draft) => applyQuickReply(draft, quick.text))}
                      >
                        {quick.label}
                      </button>
                    ))}
                  </div>
                  <p className="text-sm text-muted-foreground">
                    Quick replies only fill the box below. Edit the text, replace anything in
                    [brackets], then send.
                  </p>
                  <textarea
                    id="inbox-reply"
                    rows={4}
                    maxLength={REPLY_MAX_LENGTH}
                    className={`${FIELD_CLASS} text-base`}
                    value={reply}
                    onChange={(e) => setReply(e.target.value)}
                    placeholder="Write a helpful reply…"
                    aria-describedby="inbox-reply-count"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <span id="inbox-reply-count" className="text-xs text-muted-foreground">
                      {reply.length}/{REPLY_MAX_LENGTH}
                    </span>
                    <Button type="submit" className="min-h-11" disabled={sending || !reply.trim()}>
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
            </section>

            {/* Pane 3: details, assignment and thread actions. Stacks below
                the thread on phone and tablet widths. */}
            {conversation && (
              <aside aria-label="Conversation details" className="grid min-w-0 gap-4">
                <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
                  <h2 className="text-base font-semibold">Details</h2>
                  <dl className="mt-3 grid gap-2.5 text-sm">
                    <div className="flex items-baseline justify-between gap-3">
                      <dt className="text-muted-foreground">Channel</dt>
                      <dd className="min-w-0 text-right font-medium">
                        {channelLabel(conversation.channel)}
                      </dd>
                    </div>
                    <div className="flex items-baseline justify-between gap-3">
                      <dt className="text-muted-foreground">Status</dt>
                      <dd className="min-w-0 text-right font-medium capitalize">
                        {conversation.status}
                      </dd>
                    </div>
                    <div className="flex items-baseline justify-between gap-3">
                      <dt className="text-muted-foreground">Started</dt>
                      <dd className="min-w-0 text-right font-medium">
                        {when(conversation.created_at)}
                      </dd>
                    </div>
                    <div className="flex items-baseline justify-between gap-3">
                      <dt className="text-muted-foreground">Last message</dt>
                      <dd className="min-w-0 text-right font-medium">
                        {when(conversation.last_message_at ?? conversation.updated_at)}
                      </dd>
                    </div>
                  </dl>
                </section>
                <section
                  aria-label="Conversation assignment"
                  className="grid gap-2 rounded-xl border border-border bg-card p-5 shadow-sm"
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
                      className={`${FIELD_CLASS} min-h-11`}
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
                        : members !== null
                          ? "No team members to assign yet."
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
                <section
                  aria-label="Conversation actions"
                  className="grid gap-2 rounded-xl border border-border bg-card p-5 shadow-sm"
                >
                  <h2 className="text-base font-semibold">Actions</h2>
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-11 w-full"
                    disabled={statusBusy}
                    onClick={() => setStatus(closed ? "active" : "completed")}
                  >
                    {statusBusy ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                    {closed ? "Reopen conversation" : "Close conversation"}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-11 w-full"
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
                    className="min-h-11 w-full"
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
                        className="min-h-11 w-full"
                        disabled={deleting}
                        onClick={removeConversation}
                      >
                        {deleting ? "Deleting…" : "Confirm delete"}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        className="min-h-11 w-full"
                        disabled={deleting}
                        onClick={() => setConfirmDelete(false)}
                      >
                        Cancel
                      </Button>
                    </>
                  ) : (
                    <Button
                      type="button"
                      variant="outline"
                      className="min-h-11 w-full"
                      onClick={() => setConfirmDelete(true)}
                    >
                      <Trash2 aria-hidden="true" />
                      Delete conversation
                    </Button>
                  )}
                </section>
              </aside>
            )}
          </div>
        )}
      </OraCore>
    </StudioFrame>
  );
}
