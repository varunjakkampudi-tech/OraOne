import { describe, expect, it } from "vitest";
import { demoConversations, sampleDailyActivity, sampleMetrics } from "./oraone";

describe("sample workspace metrics", () => {
  it("derives every total and rate from the sample daily activity", () => {
    const daily = sampleDailyActivity(new Date("2026-12-20T12:00:00"));
    expect(sampleMetrics.conversations).toBe(
      daily.reduce((sum, row) => sum + row.conversations, 0),
    );
    expect(sampleMetrics.answeredByAi).toBe(daily.reduce((sum, row) => sum + row.resolved, 0));
    expect(sampleMetrics.answeredByAiPercent).toBeCloseTo(
      (sampleMetrics.answeredByAi / sampleMetrics.conversations) * 100,
    );
    expect(sampleMetrics.qualifiedLeadPercent).toBeCloseTo(
      (sampleMetrics.qualifiedLeads / sampleMetrics.conversations) * 100,
    );
  });

  it("labels the last seven days relative to today, not a fixed week", () => {
    const daily = sampleDailyActivity(new Date("2026-12-20T12:00:00"));
    expect(daily).toHaveLength(7);
    expect(daily[0]?.day).toBe("14 Dec");
    expect(daily[6]?.day).toBe("20 Dec");
  });

  it("derives attention counts from the loaded sample records", () => {
    expect(sampleMetrics.awaitingPerson).toBe(
      demoConversations.filter((c) => c.status !== "Resolved").length,
    );
  });
});
