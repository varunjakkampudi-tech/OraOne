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
import { StudioFrame } from "./studio";
import { CitationList, Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { OraCore } from "./studio-core";
import {
  CHANNEL_FILTERS,
  CONVERSATION_STATUSES,
  FIELD_CLASS,
  LEAD_STATUS_NAME,
  CHANNEL_LABEL,
  channelKey,
  channelLabel,
} from "./studio-live-shared";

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
  return (
    <StudioFrame>
      <OraCore>
        <Link
          to="/studio/inbox"
          className="inline-flex min-h-11 items-center gap-1 rounded-md text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring"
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
                {messages.length === 0 && (
                  <li className="text-muted-foreground">No messages yet.</li>
                )}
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
                  The reply is saved in this thread first. Website visitors read it in the chat;
                  other channels are sent only when that channel is set up, and the result below
                  says exactly what happened.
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
      </OraCore>
    </StudioFrame>
  );
}
