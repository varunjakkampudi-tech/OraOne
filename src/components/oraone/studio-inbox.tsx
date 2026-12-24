import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import { ChevronRight, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { listConversations, type ConversationSummary } from "@/lib/api/inbox";
import { StudioFrame } from "./studio";
import { ProductGuide } from "./product-guide";
import { EmptyState, ErrorNotice, ListSkeleton, Loading, PageHeader } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { OraCore } from "./studio-core";
import {
  CHANNEL_FILTERS,
  FIELD_CLASS,
  LEAD_STATUS_NAME,
  CHANNEL_LABEL,
  channelKey,
  channelLabel,
} from "./studio-live-shared";

function statusLabel(status: string): string {
  switch (status.toLowerCase()) {
    case "active":
    case "open":
      return "Needs reply";
    case "qualified":
      return "Lead captured";
    case "completed":
    case "closed":
      return "Completed";
    default:
      return status.charAt(0).toUpperCase() + status.slice(1);
  }
}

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
      (statusFilter === "" ||
        (statusFilter === "needs-reply"
          ? ["active", "open"].includes(c.status.toLowerCase())
          : c.status.toLowerCase() === statusFilter)),
  );

  // Clear a previous load error as soon as a new request is issued,
  // adjusting state during render instead of inside the effect below.
  const requestKey = `${reloadKey}:${submittedQuery}`;
  const [errorFor, setErrorFor] = useState(requestKey);
  if (errorFor !== requestKey) {
    setErrorFor(requestKey);
    setError("");
  }

  useEffect(() => {
    let cancelled = false;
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

  // Desktop summary rail counts, always from the full loaded list (never the
  // filtered view) so the numbers stay stable while filtering.
  const all = conversations ?? [];
  const needsReply = all.filter((c) => ["active", "open"].includes(c.status.toLowerCase()));
  const waitingLongest = [...needsReply].sort((a, b) =>
    (a.last_message_at ?? a.updated_at).localeCompare(b.last_message_at ?? b.updated_at),
  )[0];
  const summaryCounts = [
    { label: "Needs reply", value: needsReply.length, marker: true },
    {
      label: "Lead captured",
      value: all.filter((c) => c.status.toLowerCase() === "qualified").length,
      marker: false,
    },
    {
      label: "Completed",
      value: all.filter((c) => ["completed", "closed"].includes(c.status.toLowerCase())).length,
      marker: false,
    },
  ];
  const channelCounts = [...new Set(all.map((c) => channelKey(c.channel)))]
    .map((key) => ({
      key,
      label: channelLabel(key),
      value: all.filter((c) => channelKey(c.channel) === key).length,
    }))
    .sort((a, b) => b.value - a.value);

  return (
    <StudioFrame>
      <OraCore>
        <PageHeader
          title="Front Desk Inbox"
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
              className={`${FIELD_CLASS} min-h-11`}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search conversations…"
              maxLength={200}
            />
          </div>
          <Button type="submit" variant="outline" className="min-h-11">
            <Search aria-hidden="true" />
            Search
          </Button>
          <div className="grid gap-1 text-sm">
            <label htmlFor="inbox-channel">Filter by channel</label>
            <select
              id="inbox-channel"
              className={`${FIELD_CLASS} min-h-11`}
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
          {filtering && (
            <Button
              type="button"
              variant="ghost"
              className="min-h-11"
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
        <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label="Filter by status">
          {[
            { value: "", label: "All" },
            { value: "needs-reply", label: "Needs reply" },
            { value: "qualified", label: "Lead captured" },
            { value: "completed", label: "Completed" },
          ].map((chip) => (
            <button
              key={chip.value || "all"}
              type="button"
              aria-pressed={statusFilter === chip.value}
              onClick={() => setStatusFilter(chip.value)}
              className={`min-h-11 rounded-full border px-3.5 py-1.5 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring ${
                statusFilter === chip.value
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-card text-muted-foreground hover:bg-accent hover:text-foreground"
              }`}
            >
              {chip.label}
            </button>
          ))}
        </div>
        <div className="mt-5">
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
              Test an assistant to start one.
            </EmptyState>
          ) : conversations && visibleConversations.length === 0 ? (
            <EmptyState
              title="No conversations match."
              action={
                <Button
                  variant="outline"
                  onClick={() => {
                    setQuery("");
                    setSubmittedQuery("");
                    setChannelFilter("");
                    setStatusFilter("");
                  }}
                >
                  Clear search and filters
                </Button>
              }
            >
              Try different search words, or clear the search and filters to see every conversation.
            </EmptyState>
          ) : conversations ? (
            <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_17rem]">
              <div className="min-w-0">
                <p className="mb-3 text-sm text-muted-foreground" role="status">
                  {visibleConversations.length} conversation
                  {visibleConversations.length === 1 ? "" : "s"}
                  {submittedQuery ? ` matching “${submittedQuery}”` : ""}
                  {conversations.length >= 100
                    ? " · showing the 100 most recent — search to find older ones"
                    : ""}
                </p>
                <ul className="grid grid-cols-1 gap-2" aria-label="Conversations">
                  {visibleConversations.map((c) => (
                    <li key={c.id}>
                      <Link
                        to="/studio/inbox/$conversationId"
                        params={{ conversationId: c.id }}
                        className="flex items-center gap-4 rounded-xl border border-border bg-card px-4 py-4 outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring shadow-sm"
                      >
                        <span
                          aria-hidden="true"
                          className="grid size-10 shrink-0 place-items-center rounded-full bg-accent text-sm font-semibold text-primary"
                        >
                          {(c.title || "U").trim().charAt(0).toUpperCase() || "U"}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium">
                            {c.title || "Untitled conversation"}
                          </span>
                          <span className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                            <span className="rounded-full bg-muted px-2 py-0.5">
                              {channelLabel(c.channel)}
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 ${
                                ["active", "open"].includes(c.status.toLowerCase())
                                  ? "bg-(--marigold-soft) text-(--marigold-ink)"
                                  : "bg-muted"
                              }`}
                            >
                              {statusLabel(c.status)}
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
              </div>
              {/* Desktop summary rail: real counts from the loaded list. */}
              <aside
                aria-label="Inbox summary"
                className="hidden min-w-0 rounded-xl border border-border bg-card p-5 shadow-sm xl:block"
              >
                <h2 className="text-base font-semibold">Inbox summary</h2>
                <dl className="mt-3 grid gap-2.5 text-sm">
                  {summaryCounts.map((row) => (
                    <div key={row.label} className="flex items-center justify-between gap-3">
                      <dt className="flex items-center gap-2 text-muted-foreground">
                        {row.marker && row.value > 0 && (
                          <span
                            className="size-2 shrink-0 rounded-full bg-(--marigold)"
                            aria-hidden="true"
                          />
                        )}
                        {row.label}
                      </dt>
                      <dd className="font-semibold">{row.value}</dd>
                    </div>
                  ))}
                </dl>
                {waitingLongest && (
                  <div className="mt-4 border-t border-border pt-4">
                    <h3 className="text-sm font-semibold">Waiting longest</h3>
                    <Link
                      to="/studio/inbox/$conversationId"
                      params={{ conversationId: waitingLongest.id }}
                      className="mt-1 flex min-h-11 min-w-0 flex-col justify-center rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className="truncate text-sm font-medium text-primary hover:underline">
                        {waitingLongest.title || "Untitled conversation"}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        {channelLabel(waitingLongest.channel)} ·{" "}
                        {when(waitingLongest.last_message_at ?? waitingLongest.updated_at)}
                      </span>
                    </Link>
                  </div>
                )}
                {channelCounts.length > 0 && (
                  <div className="mt-4 border-t border-border pt-4">
                    <h3 className="text-sm font-semibold">By channel</h3>
                    <dl className="mt-2 grid gap-2 text-sm">
                      {channelCounts.map((row) => (
                        <div key={row.key} className="flex items-center justify-between gap-3">
                          <dt className="text-muted-foreground">{row.label}</dt>
                          <dd className="font-medium">{row.value}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}
                {conversations.length >= 100 && (
                  <p className="mt-4 text-xs text-muted-foreground">
                    Counts cover the 100 most recent conversations.
                  </p>
                )}
              </aside>
            </div>
          ) : null}
        </div>
      </OraCore>
    </StudioFrame>
  );
}
