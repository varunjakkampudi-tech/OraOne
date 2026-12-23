import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import { BookOpen, Inbox, Loader2, MessageSquare, Phone, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useStudioAgent } from "@/lib/studio-agent";
import { listConversations, type ConversationSummary } from "@/lib/api/inbox";
import { getLeadStats } from "@/lib/api/leads";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { when } from "@/lib/studio-helpers";
import {
  areaAction,
  areaStatus,
  OS_AREAS,
  type ChannelLoad,
  type OsArea,
  type OsStatus,
} from "@/lib/studio-os";
import { StudioFrame } from "./studio";
import { ComingSoonChip, LiveChip, OraCore, WeeklyBars } from "./studio-core";
import { ErrorNotice } from "./studio-ui";

// Studio dashboard: greeting, today's front-desk status, next actions, weekly
// enquiries and channel status, then every product area with its real status.
// Channel status is read for the first assistant in the first workspace.
// Nothing is written here and no count is shown without real data behind it.

const TONE_CLASS: Record<OsStatus["tone"], string> = {
  connected: "is-active",
  paused: "is-planned",
  available: "is-demo",
  planned: "is-planned",
  "not-connected": "is-planned",
  checking: "is-planned",
};

export function StatusPill({ status, className = "" }: { status: OsStatus; className?: string }) {
  return (
    <span className={`status-pill ${TONE_CLASS[status.tone]} ${className}`.trim()}>
      {status.label}
    </span>
  );
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function AreaCard({ area, load }: { area: OsArea; load: ChannelLoad }) {
  const status = areaStatus(area, load);
  const action = areaAction(area, status);
  const headingId = `os-area-${area.id}`;
  return (
    <article aria-labelledby={headingId} className="ora-card flex h-full flex-col gap-2 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 id={headingId} className="min-w-0 text-base font-semibold">
          {area.name}
        </h3>
        <StatusPill status={status} />
      </div>
      <p className="flex-1 text-sm leading-snug text-muted-foreground">{area.summary}</p>
      {action.kind === "channel" ? (
        <Button
          asChild
          variant={action.label === "Open" ? "outline" : "default"}
          className="w-full sm:w-auto sm:justify-self-start"
        >
          <Link
            to="/studio/channels/$channel"
            params={{ channel: action.channel }}
            aria-label={`${action.label} ${area.name}`}
          >
            {action.label}
          </Link>
        </Button>
      ) : (
        <Button asChild variant="outline" className="w-full sm:w-auto sm:justify-self-start">
          <Link to={action.to} aria-label={`${action.label} ${area.name}`}>
            {action.label}
          </Link>
        </Button>
      )}
    </article>
  );
}

type HubCounts = {
  conversations: ConversationSummary[] | null;
  leadsCaptured: number | null;
};

/** Real counts for the stat row; a failed read stays null and shows a dash, never a made-up number. */
function useHubCounts(workspaceId: string | null): HubCounts {
  const [counts, setCounts] = useState<HubCounts>({ conversations: null, leadsCaptured: null });
  useEffect(() => {
    let cancelled = false;
    listConversations(100)
      .then((items) => {
        if (!cancelled)
          setCounts((c) => ({ ...c, conversations: Array.isArray(items) ? items : [] }));
      })
      .catch(() => undefined);
    if (workspaceId) {
      getLeadStats(workspaceId)
        .then((stats) => {
          if (!cancelled && typeof stats?.total === "number")
            setCounts((c) => ({ ...c, leadsCaptured: stats.total }));
        })
        .catch(() => undefined);
    }
    return () => {
      cancelled = true;
    };
  }, [workspaceId]);
  return counts;
}

/** Conversations started each day of the current Monday-Sunday week. */
function weeklyValues(conversations: ConversationSummary[] | null): number[] {
  const values = [0, 0, 0, 0, 0, 0, 0];
  if (!conversations) return values;
  const monday = new Date();
  monday.setHours(0, 0, 0, 0);
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  for (const c of conversations) {
    const at = new Date(c.created_at);
    if (Number.isNaN(at.getTime())) continue;
    const day = Math.floor((at.getTime() - monday.getTime()) / 86_400_000);
    if (day >= 0 && day < 7) values[day] = (values[day] ?? 0) + 1;
  }
  return values;
}

export function StudioOsHub() {
  const view = useStudioAgent();
  const workspace = useStudioWorkspace();
  const counts = useHubCounts(workspace.id);
  const needsReply =
    counts.conversations?.filter((c) => ["active", "open"].includes(c.status.toLowerCase()))
      .length ?? null;
  const latest = (counts.conversations ?? []).slice(0, 3);
  const loading = view.channels.state === "loading";
  const websiteChat = OS_AREAS.find((a) => a.id === "website-chat");
  const chatStatus = websiteChat ? areaStatus(websiteChat, view.channels) : null;
  const chatLive = chatStatus?.tone === "connected";

  return (
    <StudioFrame>
      <OraCore>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-[24px] leading-tight font-semibold tracking-[-0.02em] sm:text-[28px]">
              {greeting()}
            </h1>
            <p className="mt-1 text-sm leading-snug text-muted-foreground">
              {view.agentName
                ? `Today's front desk for ${view.agentName}, your first assistant.`
                : "Today's front desk overview. Create an assistant to start answering visitors."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {chatLive ? (
              <LiveChip />
            ) : (
              <span className="ora-chip-soon">Website chat not live yet</span>
            )}
            <Button asChild>
              <Link to="/studio/inbox">
                <Inbox aria-hidden="true" />
                Open Inbox
              </Link>
            </Button>
          </div>
        </div>

        {loading && (
          <p className="mt-4 flex items-center gap-2 text-sm text-muted-foreground" role="status">
            <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />
            Checking your channels…
          </p>
        )}
        {view.error && (
          <div className="mt-4">
            <ErrorNotice message={view.error} onRetry={view.reload} />
          </div>
        )}

        <section
          aria-label="Today at a glance"
          className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4"
        >
          {[
            {
              label: "New enquiries",
              value: counts.conversations ? String(counts.conversations.length) : "—",
            },
            {
              label: "Leads captured",
              value: counts.leadsCaptured !== null ? String(counts.leadsCaptured) : "—",
            },
            {
              label: "Needs your reply",
              value: needsReply !== null ? String(needsReply) : "—",
            },
            { label: "Website chats", value: chatLive ? "Live" : "Not live" },
          ].map((stat) => (
            <article key={stat.label} className="ora-card p-4">
              <p className="text-[13px] leading-snug text-muted-foreground">{stat.label}</p>
              <p
                className={`mt-1 text-2xl font-semibold tracking-[-0.02em] ${
                  stat.label === "Website chats" && chatLive ? "text-primary" : ""
                } ${
                  stat.label === "Needs your reply" && (needsReply ?? 0) > 0
                    ? "text-(--marigold-ink)"
                    : ""
                }`}
              >
                {stat.value}
              </p>
            </article>
          ))}
        </section>

        <section aria-label="Next actions" className="mt-5 grid gap-3 sm:grid-cols-2">
          <article className="ora-card grid gap-2 p-4 sm:p-5">
            <span className="ora-icon-tile is-marigold">
              <Inbox className="size-5" aria-hidden="true" />
            </span>
            <h2 className="text-base font-semibold">Reply to your customers</h2>
            <p className="text-sm leading-snug text-muted-foreground">
              Visitors who chat on your website land in one inbox, ready for your reply.
            </p>
            <Button asChild className="justify-self-start">
              <Link to="/studio/inbox">Reply now</Link>
            </Button>
          </article>
          <article className="ora-card grid gap-2 p-4 sm:p-5">
            <span className="ora-icon-tile">
              <Upload className="size-5" aria-hidden="true" />
            </span>
            <h2 className="text-base font-semibold">Add your services and timings</h2>
            <p className="text-sm leading-snug text-muted-foreground">
              Help your front desk answer service questions accurately from your own documents.
            </p>
            <Button asChild variant="outline" className="justify-self-start">
              <Link to="/studio/knowledge">
                <BookOpen aria-hidden="true" />
                Manage knowledge
              </Link>
            </Button>
          </article>
        </section>

        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          <section aria-labelledby="weekly-heading" className="ora-card p-4 sm:p-5">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="weekly-heading" className="text-base font-semibold">
                Weekly enquiries
              </h2>
              <span className="text-[13px] whitespace-nowrap text-muted-foreground">Mon–Sun</span>
            </div>
            <WeeklyBars
              values={weeklyValues(counts.conversations)}
              label="Enquiries by day, Monday to Sunday"
            />
          </section>

          <section aria-labelledby="channels-heading" className="grid content-start gap-3">
            <h2 id="channels-heading" className="sr-only">
              Channels
            </h2>
            <article className="ora-card flex flex-wrap items-center gap-3 p-4">
              <span className="ora-icon-tile">
                <MessageSquare className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h3 className="text-sm font-semibold">Website AI Chat</h3>
                <p className="text-[13px] leading-snug text-muted-foreground">
                  {chatLive
                    ? "Active on your website, capturing enquiries today."
                    : "Live today once installed on your website."}
                </p>
              </div>
              {chatLive ? <LiveChip label="Live" /> : <span className="ora-chip-soon">Set up</span>}
            </article>
            <article className="ora-card flex flex-wrap items-center gap-3 p-4">
              <span className="ora-icon-tile is-marigold">
                <Phone className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <h3 className="text-sm font-semibold">WhatsApp &amp; Voice Calls</h3>
                <p className="text-[13px] leading-snug text-muted-foreground">
                  Automated WhatsApp replies and Telugu &amp; English voice reception are on the
                  roadmap.
                </p>
              </div>
              <ComingSoonChip />
            </article>
            {latest.length > 0 && (
              <article className="ora-card p-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-sm font-semibold">Latest conversations</h3>
                  {needsReply !== null && needsReply > 0 && (
                    <span className="text-[13px] text-primary">{needsReply} active</span>
                  )}
                </div>
                <ul className="mt-2 grid gap-1">
                  {latest.map((c) => (
                    <li key={c.id}>
                      <Link
                        to="/studio/inbox/$conversationId"
                        params={{ conversationId: c.id }}
                        className="flex min-h-11 flex-wrap items-center gap-x-2 gap-y-1 rounded-lg px-2 py-1.5 outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <span className="min-w-0 flex-1 truncate text-sm font-medium">
                          {c.title || "Untitled conversation"}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                            ["active", "open"].includes(c.status.toLowerCase())
                              ? "bg-(--marigold-soft) text-(--marigold-ink)"
                              : "bg-(--success-soft) text-(--success)"
                          }`}
                        >
                          {["active", "open"].includes(c.status.toLowerCase())
                            ? "Needs reply"
                            : c.status.toLowerCase() === "qualified"
                              ? "Lead captured"
                              : "Completed"}
                        </span>
                        <time
                          className="text-xs text-muted-foreground"
                          dateTime={c.last_message_at ?? c.updated_at}
                        >
                          {when(c.last_message_at ?? c.updated_at)}
                        </time>
                      </Link>
                    </li>
                  ))}
                </ul>
              </article>
            )}
            <Button asChild variant="outline" className="justify-self-start">
              <Link to="/studio/getting-started">Getting started checklist</Link>
            </Button>
          </section>
        </div>

        <section aria-labelledby="os-areas-heading" className="mt-6 grid gap-2.5">
          <h2 id="os-areas-heading" className="text-[17px] font-semibold tracking-[-0.01em]">
            Product areas
          </h2>
          <ul className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {OS_AREAS.map((area) => (
              <li key={area.id}>
                <AreaCard area={area} load={view.channels} />
              </li>
            ))}
          </ul>
        </section>
      </OraCore>
    </StudioFrame>
  );
}
