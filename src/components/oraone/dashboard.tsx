import { lazy, memo, Suspense, useMemo, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  MessageSquare,
  Bot,
  UserRoundCheck,
  CalendarCheck,
  CheckCircle2,
  Circle,
  Users,
  Download,
  SlidersHorizontal,
  ChevronDown,
  ArrowRight,
  ArrowUpRight,
  CheckCheck,
  MoreHorizontal,
  BookOpen,
  ShieldCheck,
  Activity,
  TriangleAlert,
} from "lucide-react";
const PerformanceChart = lazy(() => import("./performance-chart"));
import { Button } from "@/components/ui/button";
import { useWorkspace } from "@/lib/workspace-context";
import {
  demoAssistants,
  formatSampleNumber,
  formatSamplePercent,
  products,
  sampleDailyActivity,
  sampleMetrics,
} from "@/lib/oraone";
import { ChartSkeleton } from "./loading";
import { StatusBadge } from "./status-badge";
import "./studio-core.css";

const chartData = sampleDailyActivity();
const CHART_TABS = ["Conversation volume", "Answered by AI", "Response time"] as const;
type ChartTab = (typeof CHART_TABS)[number];

// Sample values only. No trend or percentage change is shown because there is no real comparison.
const metrics = [
  {
    label: "Total conversations",
    value: formatSampleNumber(sampleMetrics.conversations),
    note: "Website + AI Chat",
    icon: MessageSquare,
    theme: "blue",
    link: "/app/inbox",
    cta: "Inbox",
    points: "0,24 14,22 28,17 42,20 56,13 70,16 88,9",
  },
  {
    label: "Answered without a person",
    value: formatSamplePercent(sampleMetrics.answeredByAiPercent),
    note: "No handoff needed",
    icon: Bot,
    theme: "cyan",
    link: "/app/products/chat/assistants",
    cta: "AI Assistants",
    points: "0,25 14,21 28,23 42,15 56,17 70,9 88,5",
  },
  {
    label: "Qualified leads",
    value: formatSampleNumber(sampleMetrics.qualifiedLeads),
    note: `${formatSamplePercent(sampleMetrics.qualifiedLeadPercent)} conversion · ${sampleMetrics.leadsSentToCrm} to CRM`,
    icon: UserRoundCheck,
    theme: "blue",
    link: "/app/leads",
    cta: "CRM Leads",
    points: "0,24 14,26 28,17 42,20 56,11 70,14 88,5",
  },
  {
    label: "Appointments booked",
    value: formatSampleNumber(sampleMetrics.appointments),
    note: `${Math.round(sampleMetrics.appointmentsViaChatPercent)}% via website chat`,
    icon: CalendarCheck,
    theme: "violet",
    link: "/app/activity",
    cta: "Activity",
    points: "0,27 14,22 28,25 42,18 56,19 70,9 88,3",
  },
] as const;

// Density: important utilities below intentionally tighten the legacy
// unlayered page classes for this screen only (no global stylesheet change).
export const Dashboard = memo(function Dashboard() {
  const { workspace, sample } = useWorkspace();
  const [setup, setSetup] = useState(true);
  const [acknowledged, setAcknowledged] = useState(false);
  const [days, setDays] = useState("Last 7 Days");
  const [chartTab, setChartTab] = useState<ChartTab>("Conversation volume");
  const [channel, setChannel] = useState("All Channels & Products");
  const performanceData = useMemo(
    () =>
      chartData.map((d) => ({
        ...d,
        conversations:
          chartTab === "Answered by AI"
            ? 78 + (d.conversations % 8)
            : chartTab === "Response time"
              ? 1.2 + (d.conversations % 5) / 10
              : d.conversations,
        resolved:
          chartTab === "Answered by AI"
            ? 70 + (d.resolved % 8)
            : chartTab === "Response time"
              ? 0.8 + (d.resolved % 4) / 10
              : d.resolved,
      })),
    [chartTab],
  );
  function exportReport() {
    const contents = sample
      ? `OraOne sample report — illustrative data only\nMetric,Value\nConversations,${sampleMetrics.conversations}\nAI resolution,${formatSamplePercent(sampleMetrics.answeredByAiPercent)}\nQualified leads,${sampleMetrics.qualifiedLeads}\nAppointments,${sampleMetrics.appointments}\n`
      : "OraOne report\nNo connected workspace data\n";
    const url = URL.createObjectURL(new Blob([contents], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "oraone-sample-report.csv";
    a.click();
    URL.revokeObjectURL(url);
  }
  return (
    <div className="ora-core page-content dashboard-content px-4! pt-3.5! pb-5! sm:px-5! sm:pt-4!">
      <div className="page-heading dashboard-heading mb-3! gap-2.5!">
        <div>
          <h1 className="text-[23px]! leading-tight! tracking-[-0.03em]! sm:text-[26px]!">
            Good morning, Alex <span className="greeting-dot" />
          </h1>
          <p>
            {sample ? `Sample overview · ${workspace}` : `${workspace} · nothing connected yet`}
          </p>
        </div>
        <div className="page-actions">
          <label className="select-control">
            <span className="sr-only">Date range</span>
            <select aria-label="Date range" value={days} onChange={(e) => setDays(e.target.value)}>
              <option>Last 7 Days</option>
              <option>Last 14 Days</option>
              <option>Last 30 Days</option>
            </select>
            <ChevronDown />
          </label>
          <label className="select-control channel-select">
            <select
              aria-label="Channel filter"
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
            >
              <option>All Channels & Products</option>
              <option>AI Chat · Website</option>
            </select>
            <SlidersHorizontal />
          </label>
          <Button variant="outline" size="sm" onClick={exportReport}>
            <Download />
            Export report
          </Button>
        </div>
      </div>
      {sample ? (
        <div
          className="service-notice dashboard-notice mb-2.5! rounded-lg! px-3! py-2! text-[13px]! leading-snug!"
          role="note"
        >
          <ShieldCheck />
          <span>Sample workspace — changes are not saved.</span>
        </div>
      ) : (
        <div
          className="service-notice dashboard-notice mb-2.5! rounded-lg! px-3! py-2! text-[13px]! leading-snug!"
          role="note"
        >
          <ShieldCheck />
          <span>Nothing connected — no figures yet.</span>
        </div>
      )}
      {setup && sample && (
        <section className="setup-panel mb-3! rounded-xl! p-3.5! sm:p-4!">
          <div className="setup-heading">
            <div className="setup-title">
              <span className="setup-icon">
                <CheckCircle2 />
              </span>
              <h2>Finish your workspace setup</h2>
              <span className="completion-tag">3 of 5 done</span>
            </div>
            <Button
              variant="link"
              size="sm"
              className="dismiss-button"
              onClick={() => setSetup(false)}
            >
              Dismiss
            </Button>
          </div>
          <div className="setup-progress mt-2.5! mb-2.5!">
            <span />
          </div>
          <div className="setup-steps gap-2! pt-2.5!">
            <div className="setup-step completed min-h-0! rounded-lg! p-2.5!">
              <CheckCircle2 />
              <div>
                <strong>Create first AI assistant</strong>
                <small>Done</small>
              </div>
            </div>
            <div className="setup-step completed min-h-0! rounded-lg! p-2.5!">
              <CheckCircle2 />
              <div>
                <strong>Add knowledge source</strong>
                <small>{demoAssistants.find((a) => a.id === "support")?.sources} sources</small>
              </div>
            </div>
            <div className="setup-step completed min-h-0! rounded-lg! p-2.5!">
              <CheckCircle2 />
              <div>
                <strong>Connect website</strong>
                <small>Connected</small>
              </div>
            </div>
            <Link
              to="/app/products/chat/assistants/$id/playground"
              params={{ id: "support" }}
              className="setup-step next min-h-0! rounded-lg! p-2.5!"
            >
              <Circle />
              <div>
                <strong>Test your assistant</strong>
                <small>
                  Open playground <ArrowRight />
                </small>
              </div>
            </Link>
            <Link to="/app/team/invitations" className="setup-step min-h-0! rounded-lg! p-2.5!">
              <Users />
              <div>
                <strong>Invite teammates</strong>
                <small>
                  Open invitations <ArrowRight />
                </small>
              </div>
            </Link>
          </div>
        </section>
      )}
      <div className="section-eyebrow mb-2! gap-2.5!">
        <span>WORKSPACE PERFORMANCE</span>
        <span className="sample-label">
          {sample ? "Sample totals" : "No live data"} · {days}
        </span>
      </div>
      <section className="metric-grid mb-3! gap-2.5!">
        {metrics.map((m, i) => (
          <article
            className={`metric-card metric-${m.theme} min-h-0! rounded-xl! p-3.5! shadow-sm! transition-shadow! hover:shadow!`}
            key={m.label}
          >
            <div className="metric-top mb-1.5!">
              <h3>{m.label}</h3>
              <span className="grid! size-7! shrink-0! place-items-center! rounded-lg! bg-accent! text-primary! [&>svg]:size-4!">
                <m.icon />
              </span>
            </div>
            {sample ? (
              <span className="status-pill is-demo sample-badge">Sample data</span>
            ) : (
              <span className="status-pill is-planned sample-badge">Unavailable</span>
            )}
            <div className="metric-value mt-1! text-[26px]! leading-none! tracking-[-0.02em]!">
              {sample
                ? days === "Last 7 Days"
                  ? m.value
                  : i === 1
                    ? formatSamplePercent(sampleMetrics.answeredByAiPercent)
                    : (
                        Number(m.value.replace(",", "")) * (days === "Last 14 Days" ? 2 : 4)
                      ).toLocaleString()
                : "—"}
            </div>
            <p className="mt-1! text-[13px]! leading-snug!">{sample ? m.note : "No data yet"}</p>
            <div className="metric-bottom mt-2.5! pt-2!">
              {!sample ? (
                <span className="metric-footnote">Not measured</span>
              ) : i === 0 ? (
                <svg
                  className="mini-chart"
                  viewBox="0 0 90 34"
                  role="img"
                  aria-label="Sample conversation trend"
                >
                  <polyline points={m.points} />
                </svg>
              ) : (
                <span className="metric-footnote">
                  {i === 1 ? (
                    <>
                      <span className="resolution-ring" />
                      {formatSampleNumber(sampleMetrics.answeredByAi)} answered by AI
                    </>
                  ) : i === 2 ? (
                    <>
                      <span className="status-dot" />
                      HubSpot sample
                    </>
                  ) : (
                    <>Website & AI Chat</>
                  )}
                </span>
              )}
              <Link to={m.link}>
                {m.cta}
                <ArrowRight />
              </Link>
            </div>
          </article>
        ))}
      </section>
      {!acknowledged && sample && (
        <section className="attention-panel mb-3! rounded-xl! p-3.5!">
          <div className="attention-heading pb-2.5!">
            <div className="attention-title">
              <span className="attention-symbol" aria-hidden="true">
                <TriangleAlert />
              </span>
              <div>
                <h2>
                  Needs your attention{" "}
                  <span className="attention-badge">{sampleMetrics.attentionItems} items</span>
                </h2>
                <p>Sample items to check.</p>
              </div>
            </div>
            <Button
              variant="link"
              size="sm"
              className="acknowledge"
              onClick={() => setAcknowledged(true)}
            >
              Mark all as reviewed <CheckCheck />
            </Button>
          </div>
          <div className="attention-grid gap-2! pt-2.5!">
            <article className="attention-card danger min-h-0! rounded-lg! p-3!">
              <div className="flag-label">
                <span className="status-dot" />
                Waiting for a person<small>Urgent</small>
              </div>
              <h3>{sampleMetrics.awaitingPerson} conversations awaiting a teammate</h3>
              <p>Ready for human follow-up.</p>
              <Link to="/app/inbox">
                Open Inbox ({sampleMetrics.awaitingPerson})
                <ArrowRight />
              </Link>
            </article>
            <article className="attention-card info min-h-0! rounded-lg! p-3!">
              <div className="flag-label">
                <span className="status-dot" />
                Knowledge to review<small>Pending</small>
              </div>
              <h3>{sampleMetrics.assistantsToReview} assistants need your review</h3>
              <p>Keep answers accurate.</p>
              <Link to="/app/products/chat/knowledge">
                Review Sources
                <ArrowRight />
              </Link>
            </article>
            <article className="attention-card info min-h-0! rounded-lg! p-3!">
              <div className="flag-label">
                <span className="status-dot" />
                Strong leads<small>Score 85+</small>
              </div>
              <h3>{sampleMetrics.leadsNeedingFollowUp} leads requiring follow-up</h3>
              <p>Ready for your sales team.</p>
              <Link to="/app/leads">
                Review Leads
                <ArrowRight />
              </Link>
            </article>
            <article className="attention-card neutral min-h-0! rounded-lg! p-3!">
              <div className="flag-label">
                <span className="status-dot" />
                Connection check<small>Check needed</small>
              </div>
              <h3>{sampleMetrics.connectionsNeedingAttention} connection needs attention</h3>
              <p>Check the CRM connection.</p>
              <Link to="/app/integrations/connected">
                View Connections
                <ArrowRight />
              </Link>
            </article>
          </div>
        </section>
      )}
      <section className="chart-panel mb-4! rounded-xl! px-3.5! pt-3.5! pb-1.5! sm:px-4!">
        <div className="panel-heading mb-2.5! gap-2.5!">
          <div>
            <h2>Conversations over time</h2>
            <p>Sample daily totals.</p>
          </div>
          <div className="segmented-control">
            {CHART_TABS.map((tab) => (
              <Button
                key={tab}
                variant="ghost"
                size="sm"
                className={tab === chartTab ? "segment-active" : ""}
                aria-pressed={tab === chartTab}
                onClick={() => setChartTab(tab)}
              >
                {tab}
              </Button>
            ))}
          </div>
        </div>
        <div className="chart-legend">
          <span>
            <i className="legend-blue" />
            Total conversations{" "}
            <strong>{sample ? formatSampleNumber(sampleMetrics.conversations) : "—"}</strong>
          </span>
          <span>
            <i className="legend-cyan" />
            Answered by AI{" "}
            <strong>
              {sample
                ? `${formatSampleNumber(sampleMetrics.answeredByAi)} (${formatSamplePercent(sampleMetrics.answeredByAiPercent)})`
                : "—"}
            </strong>
          </span>
          <span className="live-caption">
            <span className="status-dot" />
            Sample data · {channel === "AI Chat · Website" ? "Website" : "All channels"}
          </span>
        </div>
        <div className="performance-chart">
          {sample ? (
            <Suspense fallback={<ChartSkeleton />}>
              <PerformanceChart data={performanceData} />
            </Suspense>
          ) : (
            <div className="empty-state">
              <Activity />
              <h3>No conversations yet</h3>
              <p>Add the website chat widget to start receiving customer messages.</p>
              <Button asChild variant="outline" size="sm">
                <Link to="/app/products/chat/assistants/$id/widget" params={{ id: "support" }}>
                  Set up the widget
                  <ArrowRight />
                </Link>
              </Button>
            </div>
          )}
        </div>
      </section>
      <div className="dashboard-lower mb-4! gap-4! pb-4!">
        {sample ? (
          <>
            <section>
              <div className="panel-heading mb-2.5! gap-2.5!">
                <div>
                  <h2>Your AI assistants</h2>
                  <p>Sample assistants.</p>
                </div>
                <Button variant="link" asChild size="sm">
                  <Link to="/app/products/chat/assistants">
                    View all
                    <ArrowRight />
                  </Link>
                </Button>
              </div>
              <div className="assistant-summary py-2.5!">
                <span className="assistant-icon">
                  <Bot />
                </span>
                <div>
                  <h3>Customer Support</h3>
                  <p>Website · {demoAssistants.find((a) => a.id === "support")?.sources} sources</p>
                </div>
                <span className="status-pill is-demo">Sample</span>
                <Button
                  asChild
                  variant="ghost"
                  size="icon"
                  title="Open support assistant"
                  aria-label="Open support assistant"
                >
                  <Link to="/app/products/chat/assistants/$id" params={{ id: "support" }}>
                    <ArrowUpRight />
                  </Link>
                </Button>
              </div>
              <div className="assistant-summary py-2.5!">
                <span className="assistant-icon">
                  <UserRoundCheck />
                </span>
                <div>
                  <h3>Sales Assistant</h3>
                  <p>
                    Lead qualification · {demoAssistants.find((a) => a.id === "sales")?.sources}{" "}
                    sources
                  </p>
                </div>
                <span className="status-pill is-demo">Sample</span>
                <Button
                  asChild
                  variant="ghost"
                  size="icon"
                  title="Open sales assistant"
                  aria-label="Open sales assistant"
                >
                  <Link to="/app/products/chat/assistants/$id" params={{ id: "sales" }}>
                    <ArrowUpRight />
                  </Link>
                </Button>
              </div>
            </section>
            <section>
              <div className="panel-heading mb-2.5! gap-2.5!">
                <div>
                  <h2>Workspace activity</h2>
                  <p>Sample workspace.</p>
                </div>
                <Button
                  asChild
                  variant="ghost"
                  size="icon"
                  title="All activity"
                  aria-label="All activity"
                >
                  <Link to="/app/activity">
                    <MoreHorizontal />
                  </Link>
                </Button>
              </div>
              <div className="activity-row py-2.5!">
                <span className="activity-icon">
                  <BookOpen />
                </span>
                <div>
                  <strong>Knowledge sources reviewed</strong>
                  <p>Customer Support</p>
                </div>
                <small>12m ago</small>
              </div>
              <div className="activity-row py-2.5!">
                <span className="activity-icon">
                  <Users />
                </span>
                <div>
                  <strong>New leads captured</strong>
                  <p>Website assistant</p>
                </div>
                <small>34m ago</small>
              </div>
            </section>
          </>
        ) : (
          <div className="empty-state">
            <h3>No assistants or activity yet</h3>
            <p>Create an assistant to see its activity here.</p>
            <Button asChild variant="outline" size="sm">
              <Link to="/app/products/chat/assistants/new">
                Create an assistant
                <ArrowRight />
              </Link>
            </Button>
          </div>
        )}
      </div>
      <section className="product-directory-section pb-4!">
        <div className="panel-heading mb-2.5! gap-2.5!">
          <div>
            <h2>Products</h2>
            <p>All in one place.</p>
          </div>
          <Button asChild variant="link" size="sm">
            <Link to="/app/products">
              Explore products
              <ArrowRight />
            </Link>
          </Button>
        </div>
        <div className="compact-products">
          {products.map((p, i) => (
            <div key={p.slug}>
              <span className="product-number">{String(i + 1).padStart(2, "0")}</span>
              <strong>{p.name}</strong>
              <StatusBadge status={p.slug === "chat" ? "available" : "planned"} />
            </div>
          ))}
        </div>
      </section>
      <footer className="page-footer py-3!">
        <span>© 2026 OraOne · Sample workspace</span>
        <div>
          <Link to="/docs">Documentation</Link>
          <Link to="/help">
            Help & Support
            <ArrowUpRight />
          </Link>
        </div>
      </footer>
    </div>
  );
});
