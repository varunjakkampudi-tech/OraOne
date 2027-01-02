import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import { getAdminVoiceLatency, type VoiceLatency } from "@/lib/api/admin-voice-latency";
import { AdminVoiceLatencyPanel } from "./admin-voice-latency";

vi.mock("@/lib/api/admin-voice-latency", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api/admin-voice-latency")>();
  return { ...original, getAdminVoiceLatency: vi.fn() };
});

const populated: VoiceLatency = {
  generated_at: "2027-01-02T12:00:00Z",
  limit: 50,
  turns_returned: 2,
  summary: {
    turns_with_latency: 1,
    avg_latency_ms: 1240,
    p50_latency_ms: 1240,
    p95_latency_ms: 1240,
    max_latency_ms: 1240,
  },
  turns: [
    {
      id: "turn-2",
      conversation_id: "conv-1",
      organization_id: "org-1",
      created_at: "2027-01-02T11:59:00Z",
      latency_ms: null,
      model: null,
      generated: null,
      reply_chars: 42,
    },
    {
      id: "turn-1",
      conversation_id: "conv-1",
      organization_id: "org-1",
      created_at: "2027-01-02T11:58:00Z",
      latency_ms: 1240,
      model: "model-a",
      generated: true,
      reply_chars: 87,
    },
  ],
  note: "Latency is the model generation time recorded when each voice reply was produced.",
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getAdminVoiceLatency).mockResolvedValue(populated);
});

describe("AdminVoiceLatencyPanel", () => {
  it("shows summary and per-turn latency, with no value where none was recorded", async () => {
    render(<AdminVoiceLatencyPanel />);
    expect(await screen.findByText("Latest voice turns, newest first")).toBeTruthy();
    expect(screen.getByText("Turns with recorded latency")).toBeTruthy();
    // 1,240 ms appears in the summary rows and the turn row.
    expect(screen.getAllByText("1,240 ms").length).toBeGreaterThan(1);
    expect(screen.getByText("model-a")).toBeTruthy();
    expect(screen.getByText("87 chars")).toBeTruthy();
    // The turn without recorded latency shows an em dash, not an estimate.
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
  });

  it("shows an honest empty state before any voice turn is recorded", async () => {
    vi.mocked(getAdminVoiceLatency).mockResolvedValue({
      ...populated,
      turns_returned: 0,
      turns: [],
      summary: {
        turns_with_latency: 0,
        avg_latency_ms: null,
        p50_latency_ms: null,
        p95_latency_ms: null,
        max_latency_ms: null,
      },
    });
    render(<AdminVoiceLatencyPanel />);
    expect(await screen.findByText(/No voice turns recorded yet/)).toBeTruthy();
  });

  it("asks for a platform administrator on 403", async () => {
    vi.mocked(getAdminVoiceLatency).mockRejectedValue(new ApiError(403, "Forbidden"));
    render(<AdminVoiceLatencyPanel />);
    await waitFor(() =>
      expect(screen.getByText("Platform administrator access required")).toBeTruthy(),
    );
  });
});
