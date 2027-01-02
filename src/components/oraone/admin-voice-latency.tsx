import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { ApiError, messageOf } from "@/lib/api/client";
import {
  formatLatencyMs,
  getAdminVoiceLatency,
  type VoiceLatency,
} from "@/lib/api/admin-voice-latency";

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; data: VoiceLatency }
  | { kind: "signin"; message: string }
  | { kind: "error"; message: string };

function SummaryTable({ data }: { data: VoiceLatency }) {
  const rows: [string, string][] = [
    ["Voice turns shown", String(data.turns_returned)],
    ["Turns with recorded latency", String(data.summary.turns_with_latency)],
    ["Average latency", formatLatencyMs(data.summary.avg_latency_ms)],
    ["Median (p50) latency", formatLatencyMs(data.summary.p50_latency_ms)],
    ["p95 latency", formatLatencyMs(data.summary.p95_latency_ms)],
    ["Slowest turn", formatLatencyMs(data.summary.max_latency_ms)],
  ];
  return (
    <table className="w-full text-sm">
      <caption className="mb-2 text-left font-semibold">Summary (turns shown)</caption>
      <tbody className="divide-y">
        {rows.map(([label, value]) => (
          <tr key={label}>
            <th scope="row" className="py-2 pr-4 text-left font-normal">
              {label}
            </th>
            <td className="py-2 text-right tabular-nums">{value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function TurnsTable({ data }: { data: VoiceLatency }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="mb-2 text-left font-semibold">Latest voice turns, newest first</caption>
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th scope="col" className="py-1 pr-3 font-medium">
              Time
            </th>
            <th scope="col" className="py-1 pr-3 text-right font-medium">
              Latency
            </th>
            <th scope="col" className="py-1 pr-3 font-medium">
              Model
            </th>
            <th scope="col" className="py-1 text-right font-medium">
              Reply length
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {data.turns.map((turn) => (
            <tr key={turn.id}>
              <td className="py-2 pr-3 tabular-nums">
                {turn.created_at ? new Date(turn.created_at).toLocaleString() : "—"}
              </td>
              <td className="py-2 pr-3 text-right tabular-nums">
                {formatLatencyMs(turn.latency_ms)}
              </td>
              <td className="py-2 pr-3">{turn.model ?? "—"}</td>
              <td className="py-2 text-right tabular-nums">{turn.reply_chars} chars</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Per-turn voice latency from recorded voice conversations. Before any
 * voice call has been answered this is an honest empty state, and turns
 * recorded without a latency show no value rather than an estimate.
 */
export function AdminVoiceLatencyPanel() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    getAdminVoiceLatency()
      .then((data) => {
        if (active) setState({ kind: "ready", data });
      })
      .catch((error: unknown) => {
        if (!active) return;
        if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
          setState({
            kind: "signin",
            message:
              error.status === 403
                ? "This account is not a platform administrator. Only super-admins and admins can view voice latency."
                : "Sign in with a platform administrator account to view voice latency.",
          });
        } else {
          setState({
            kind: "error",
            message: messageOf(error, "Voice latency could not be loaded. Try again shortly."),
          });
        }
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <section
      aria-labelledby="admin-voice-latency-heading"
      className="admin-section"
      aria-busy={state.kind === "loading"}
    >
      <h2 id="admin-voice-latency-heading">Voice turn latency</h2>
      <p className="admin-table-summary">
        Model generation time recorded for each voice reply, newest first. This view loads no
        transcript text, caller numbers or customer identity.
      </p>

      {state.kind === "loading" && (
        <p className="text-sm text-muted-foreground">Loading voice latency…</p>
      )}

      {state.kind === "signin" && (
        <div className="admin-access-notice">
          <ShieldCheck />
          <div>
            <strong>Platform administrator access required</strong>
            <p>{state.message}</p>
          </div>
        </div>
      )}

      {state.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {state.message}
        </p>
      )}

      {state.kind === "ready" && state.data.turns_returned === 0 && (
        <p className="text-sm text-muted-foreground">
          No voice turns recorded yet. Once a voice call is answered, each reply and its recorded
          latency will appear here.
        </p>
      )}

      {state.kind === "ready" && state.data.turns_returned > 0 && (
        <div className="grid gap-8">
          <SummaryTable data={state.data} />
          <TurnsTable data={state.data} />
          <p className="text-xs text-muted-foreground">
            {state.data.note} Generated {new Date(state.data.generated_at).toLocaleString()}.
          </p>
        </div>
      )}
    </section>
  );
}
