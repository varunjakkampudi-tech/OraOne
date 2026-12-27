import { describe, expect, it } from "vitest";
import { matchesQuery, statusLabel, type ConfigItem } from "@/lib/admin-config";

const item: ConfigItem = {
  name: "RESEND_API_KEY",
  group: "Email",
  kind: "secret",
  required: true,
  description: "Sends sign-in codes and notifications.",
  console_managed: true,
  is_set: false,
  source: "not_set",
  overridden: false,
  masked_tail: null,
  value: null,
};

describe("admin config search", () => {
  it("matches everything for an empty or blank query", () => {
    expect(matchesQuery(item, "")).toBe(true);
    expect(matchesQuery(item, "   ")).toBe(true);
  });

  it("matches name, group and description without case sensitivity", () => {
    expect(matchesQuery(item, "resend")).toBe(true);
    expect(matchesQuery(item, "EMAIL")).toBe(true);
    expect(matchesQuery(item, "sign-in codes")).toBe(true);
    expect(matchesQuery(item, "  resend  ")).toBe(true);
  });

  it("does not match unrelated text", () => {
    expect(matchesQuery(item, "billing")).toBe(false);
    expect(matchesQuery(item, "resend billing")).toBe(false);
  });
});

describe("admin config status label", () => {
  it("reads set values as set, required or not", () => {
    expect(statusLabel({ is_set: true, required: true })).toEqual({
      label: "Set",
      tone: "ok",
    });
    expect(statusLabel({ is_set: true, required: false })).toEqual({
      label: "Set",
      tone: "ok",
    });
  });

  it("flags a missing required value", () => {
    expect(statusLabel({ is_set: false, required: true })).toEqual({
      label: "Required, not set",
      tone: "missing",
    });
  });

  it("reads a missing optional value as not set", () => {
    expect(statusLabel({ is_set: false, required: false })).toEqual({
      label: "Not set",
      tone: "optional",
    });
  });
});
