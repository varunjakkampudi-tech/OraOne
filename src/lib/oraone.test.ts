import { describe, expect, it } from "vitest";
import {
  demoAssistants,
  demoConversations,
  demoCustomers,
  demoKnowledgeSources,
  sampleDailyActivity,
  pageHead,
  sampleMetrics,
} from "./oraone";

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
    // Lead and appointment totals are sums of the daily records, never
    // separate constants that could drift from them.
    expect(sampleMetrics.qualifiedLeads).toBe(
      daily.reduce((sum, row) => sum + row.qualifiedLeads, 0),
    );
    expect(sampleMetrics.qualifiedLeads).toBe(326);
    expect(sampleMetrics.leadsSentToCrm).toBe(
      daily.reduce((sum, row) => sum + row.leadsSentToCrm, 0),
    );
    expect(sampleMetrics.leadsSentToCrm).toBe(48);
    expect(sampleMetrics.appointments).toBe(daily.reduce((sum, row) => sum + row.appointments, 0));
    expect(sampleMetrics.appointments).toBe(94);
    expect(sampleMetrics.appointmentsViaChat).toBe(
      daily.reduce((sum, row) => sum + row.appointmentsViaChat, 0),
    );
    expect(sampleMetrics.appointmentsViaChat).toBe(77);
    expect(sampleMetrics.appointmentsViaChatPercent).toBeCloseTo((77 / 94) * 100);
    for (const row of daily) {
      expect(row.appointmentsViaChat).toBeLessThanOrEqual(row.appointments);
      expect(row.leadsSentToCrm).toBeLessThanOrEqual(row.qualifiedLeads);
    }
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
    expect(sampleMetrics.unreadConversations).toBe(
      demoConversations.filter((c) => c.unread).length,
    );
    expect(sampleMetrics.sampleConversations).toBe(demoConversations.length);
    expect(sampleMetrics.sampleCustomers).toBe(demoCustomers.length);
    expect(sampleMetrics.attentionItems).toBe(4);
  });

  it("derives assistant and knowledge counts from the central sample records", () => {
    expect(sampleMetrics.assistantsToReview).toBe(demoAssistants.length);
    expect(sampleMetrics.knowledgeSources).toBe(
      demoAssistants.find((a) => a.id === "support")?.sources,
    );
    expect(sampleMetrics.knowledgeDocuments).toBe(
      demoKnowledgeSources.filter((s) => s.type === "Document").length,
    );
    expect(sampleMetrics.knowledgeWebsites).toBe(
      demoKnowledgeSources.filter((s) => s.type === "Website").length,
    );
  });
});

describe("private page descriptions", () => {
  it("describes sign-up as sign-up, not sign-in, while staying noindex", () => {
    const head = pageHead("Sign Up · Auth", "/auth/sign-up");
    const meta = new Map(
      head.meta.map((entry) => [
        "title" in entry ? "title" : (entry.name ?? entry.property),
        "title" in entry ? entry.title : entry.content,
      ]),
    );
    expect(meta.get("description")).toContain("Create your free OraOne account");
    expect(meta.get("robots")).toBe("noindex, follow");
    expect(head.links).toEqual([]);
  });
});
