import { useEffect, useState } from "react";
import { messageOf } from "@/lib/api/client";
import { getAdminCohortAnalytics, type CohortAnalytics } from "@/lib/api/admin-analytics";
import { formatCount } from "@/lib/admin-analytics";

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; data: CohortAnalytics }
  | { kind: "error"; message: string };

const WEEK_CHOICES = [4, 8, 12, 26];

function pctText(pct: number | null): string {
  return pct === null ? "—" : `${pct}%`;
}

function FunnelTable({ data }: { data: CohortAnalytics }) {
  const { funnel } = data;
  return (
    <div className="grid gap-2">
      <table className="w-full text-sm">
        <caption className="mb-2 text-left font-semibold">
          Activation funnel (organizations created in the last {data.weeks} weeks)
        </caption>
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th scope="col" className="py-1 pr-3 font-medium">
              Stage
            </th>
            <th scope="col" className="py-1 pr-3 text-right font-medium">
              Organizations
            </th>
            <th scope="col" className="py-1 pr-3 text-right font-medium">
              Of signups
            </th>
            <th scope="col" className="py-1 text-right font-medium">
              From previous stage
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {funnel.stages.map((stage) => (
            <tr key={stage.key}>
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                {stage.label}
              </th>
              <td className="py-2 pr-3 text-right tabular-nums">
                {formatCount(stage.organizations)}
              </td>
              <td className="py-2 pr-3 text-right tabular-nums">{pctText(stage.pct_of_signups)}</td>
              <td className="py-2 text-right tabular-nums">{pctText(stage.step_pct)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-xs text-muted-foreground">
        Median time to first assistant:{" "}
        {funnel.median_days_to_first_assistant === null
          ? "no organization has reached this stage yet"
          : `${funnel.median_days_to_first_assistant} days`}
        . Median time to first conversation:{" "}
        {funnel.median_days_to_first_conversation === null
          ? "no organization has reached this stage yet"
          : `${funnel.median_days_to_first_conversation} days`}
        . {funnel.note}
      </p>
    </div>
  );
}

function CohortTable({ data }: { data: CohortAnalytics }) {
  const offsets = Array.from({ length: data.weeks }, (_, index) => index);
  return (
    <div className="grid gap-2">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="mb-2 text-left font-semibold">
            Weekly signup cohorts and retention
          </caption>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th scope="col" className="py-1 pr-3 font-medium">
                Week of (UTC)
              </th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">
                Signups
              </th>
              {offsets.map((offset) => (
                <th
                  key={offset}
                  scope="col"
                  className="py-1 pr-3 text-right font-medium"
                  title={
                    offset === 0
                      ? "Active in the signup week"
                      : `Active ${offset} week${offset === 1 ? "" : "s"} after signup`
                  }
                >
                  W{offset}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {data.cohorts.map((cohort) => (
              <tr key={cohort.week_start}>
                <th scope="row" className="py-2 pr-3 text-left font-normal tabular-nums">
                  {cohort.week_start}
                </th>
                <td className="py-2 pr-3 text-right tabular-nums">{formatCount(cohort.signups)}</td>
                {offsets.map((offset) => {
                  const cell = cohort.retention.find((entry) => entry.week_offset === offset);
                  if (!cell) {
                    return (
                      <td key={offset} className="py-2 pr-3 text-right text-muted-foreground">
                        —
                      </td>
                    );
                  }
                  return (
                    <td
                      key={offset}
                      className="py-2 pr-3 text-right tabular-nums"
                      title={`${formatCount(cell.active_organizations)} of ${formatCount(
                        cohort.signups,
                      )} organizations active${cell.partial ? " (current week, partial)" : ""}`}
                    >
                      {pctText(cell.pct)}
                      {cell.partial ? "*" : ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        * Current week ({data.current_week_start}) is still running, so its column is partial.{" "}
        {data.activity_signal}
      </p>
    </div>
  );
}

/**
 * Cohort retention and activation funnel, below the 30-day overview.
 * Loads independently so a failure here never hides the overview.
 */
export function AdminCohortsPanel() {
  const [weeks, setWeeks] = useState(12);
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    getAdminCohortAnalytics(weeks)
      .then((data) => {
        if (active) setState({ kind: "ready", data });
      })
      .catch((error: unknown) => {
        if (active) {
          setState({
            kind: "error",
            message: messageOf(error, "Cohort analytics could not be loaded. Try again shortly."),
          });
        }
      });
    return () => {
      active = false;
    };
  }, [weeks]);

  return (
    <div className="grid gap-6" aria-busy={state.kind === "loading"}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-base font-semibold">Cohorts, retention and activation</h3>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          Window
          <select
            aria-label="Cohort window in weeks"
            className="rounded border bg-background px-2 py-1 text-sm text-foreground"
            value={weeks}
            onChange={(event) => {
              setState({ kind: "loading" });
              setWeeks(Number(event.target.value));
            }}
          >
            {WEEK_CHOICES.map((choice) => (
              <option key={choice} value={choice}>
                Last {choice} weeks
              </option>
            ))}
          </select>
        </label>
      </div>

      {state.kind === "loading" && (
        <p className="text-sm text-muted-foreground">Loading cohorts…</p>
      )}
      {state.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {state.message}
        </p>
      )}
      {state.kind === "ready" && (
        <>
          <p className="text-sm text-muted-foreground">{state.data.note}</p>
          <FunnelTable data={state.data} />
          <CohortTable data={state.data} />
          <p className="text-xs text-muted-foreground">{state.data.acquisition_channel.note}</p>
        </>
      )}
    </div>
  );
}
