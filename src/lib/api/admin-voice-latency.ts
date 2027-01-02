// Per-turn voice latency for platform administrators. The server returns
// ids, timestamps, model names, reply lengths and recorded latencies only:
// no transcript text, caller numbers or customer identity.

import { apiRequest } from "./client";

export type VoiceLatencyTurn = {
  id: string;
  conversation_id: string;
  organization_id: string;
  created_at: string | null;
  latency_ms: number | null;
  model: string | null;
  generated: boolean | null;
  reply_chars: number;
};

export type VoiceLatency = {
  generated_at: string;
  limit: number;
  turns_returned: number;
  summary: {
    turns_with_latency: number;
    avg_latency_ms: number | null;
    p50_latency_ms: number | null;
    p95_latency_ms: number | null;
    max_latency_ms: number | null;
  };
  turns: VoiceLatencyTurn[];
  note: string;
};

export function getAdminVoiceLatency(limit = 50): Promise<VoiceLatency> {
  return apiRequest<VoiceLatency>(`/super-admin/voice/latency?limit=${limit}`);
}

/** "1,240 ms", or an em dash when no latency was recorded for the turn. */
export function formatLatencyMs(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return `${Math.round(value).toLocaleString("en-IN")} ms`;
}
