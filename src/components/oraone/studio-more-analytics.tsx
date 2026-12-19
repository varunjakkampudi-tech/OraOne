import { useEffect, useState } from "react";
import { messageOf } from "@/lib/api/client";
import { getAnalyticsOverview, type AnalyticsOverview } from "@/lib/api/analytics";
import { useStudioWorkspace } from "@/lib/studio-workspace";
import { StudioFrame } from "./studio";
import { Loading, Notice } from "./studio-ui";

export function AnalyticsPage() {
  const workspace = useStudioWorkspace();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [error, setError] = useState("");

  // Clear a previous load error as soon as the workspace/period changes,
  // adjusting state during render instead of inside the effect below.
  const analyticsKey = `${workspace.id}:${days}`;
  const [errorFor, setErrorFor] = useState(analyticsKey);
  if (errorFor !== analyticsKey) {
    setErrorFor(analyticsKey);
    setError("");
    // Never present the previous workspace/period totals as current.
    setData(null);
  }

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    getAnalyticsOverview(workspace.id, days)
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((err) => {
        if (!cancelled) setError(messageOf(err, "Couldn't load analytics."));
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id, days]);

  const totals = data
    ? ([
        ["Conversations", data.totals.conversations],
        ["Messages", data.totals.messages],
        ["Agents", data.totals.agents],
        ["Documents", data.totals.documents],
        ["Qualified", data.totals.qualified_conversations],
        ["Conversion", `${data.totals.conversion_rate}%`],
      ] as const)
    : [];

  return (
    <StudioFrame>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Analytics</h1>
      <p className="mt-2 text-muted-foreground">
        Activity for this workspace over the selected period.
      </p>
      {workspace.error && (
        <div className="mt-4">
          <Notice kind="error">{workspace.error}</Notice>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <Notice kind="error">{error}</Notice>
        </div>
      )}
      {workspace.loaded && !workspace.id && !workspace.error && (
        <p className="mt-6 text-muted-foreground">Create a workspace to see analytics.</p>
      )}
      {workspace.id && (
        <div className="mt-6 flex items-center gap-2">
          <label htmlFor="range" className="text-sm">
            Period
          </label>
          <select
            id="range"
            className="rounded-md border border-input bg-background px-3 py-2"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </div>
      )}
      {workspace.id && !data && !error && (
        <div className="mt-6">
          <Loading label="Loading analytics…" />
        </div>
      )}
      {data && (
        <>
          <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Totals">
            {totals.map(([label, value]) => (
              <div key={label} className="rounded-lg border border-border bg-card p-4 shadow-sm">
                <dt className="text-sm text-muted-foreground">{label}</dt>
                <dd className="mt-1 text-2xl font-semibold">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-6 grid gap-6 md:grid-cols-2">
            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-xl font-semibold">Conversations by status</h2>
              <ul className="mt-3 grid gap-1 text-sm">
                {Object.entries(data.breakdowns.conversations_by_status).map(([k, v]) => (
                  <li key={k} className="flex justify-between">
                    <span>{k}</span>
                    <span>{v}</span>
                  </li>
                ))}
                {Object.keys(data.breakdowns.conversations_by_status).length === 0 && (
                  <li className="text-muted-foreground">No conversations in this period.</li>
                )}
              </ul>
            </section>
            <section className="rounded-xl border border-border bg-card p-5 shadow-sm">
              <h2 className="text-xl font-semibold">Top assistants</h2>
              <ul className="mt-3 grid gap-1 text-sm">
                {data.top_agents.map((a) => (
                  <li key={a.agent_id} className="flex justify-between">
                    <span>{a.name}</span>
                    <span>{a.conversations}</span>
                  </li>
                ))}
                {data.top_agents.length === 0 && (
                  <li className="text-muted-foreground">No assistant activity yet.</li>
                )}
              </ul>
            </section>
          </div>
        </>
      )}
    </StudioFrame>
  );
}
