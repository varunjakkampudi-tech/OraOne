import { describe, expect, it } from "vitest";
import { QUICK_REPLIES, REPLY_MAX_LENGTH, applyQuickReply } from "@/lib/quick-replies";

describe("quick replies", () => {
  it("offers a small, unique set of starters", () => {
    expect(QUICK_REPLIES.length).toBeGreaterThanOrEqual(4);
    expect(QUICK_REPLIES.length).toBeLessThanOrEqual(8);
    const ids = QUICK_REPLIES.map((r) => r.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const reply of QUICK_REPLIES) {
      expect(reply.label.trim()).not.toBe("");
      expect(reply.text.trim()).not.toBe("");
      expect(reply.text.length).toBeLessThanOrEqual(REPLY_MAX_LENGTH);
    }
  });

  it("never invents business facts: specifics stay as bracketed prompts", () => {
    for (const reply of QUICK_REPLIES) {
      expect(reply.text).not.toMatch(/₹|\$\d|\d+\s*(am|pm)/i);
    }
  });

  it("fills an empty draft", () => {
    expect(applyQuickReply("", "Thank you.")).toBe("Thank you.");
    expect(applyQuickReply("   ", "Thank you.")).toBe("Thank you.");
  });

  it("keeps a half-written draft and appends after a blank line", () => {
    expect(applyQuickReply("Hello, about your visit", "Thank you.")).toBe(
      "Hello, about your visit\n\nThank you.",
    );
  });

  it("caps the result at the reply box limit", () => {
    const draft = "a".repeat(REPLY_MAX_LENGTH);
    expect(applyQuickReply(draft, "Thank you.").length).toBe(REPLY_MAX_LENGTH);
  });

  it("ignores an empty starter", () => {
    expect(applyQuickReply("Hello", "  ")).toBe("Hello");
  });
});
