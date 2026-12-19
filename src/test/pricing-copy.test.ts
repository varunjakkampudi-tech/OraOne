import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { marketingPages } from "@/content/site/marketing";
import type { PricingPage } from "@/content/site/types";

// Billing is off and paid plans do not exist yet, so the pricing page must
// stay an honest free-beta / request-access page: no invented prices, no
// paid checkout claims, and a real way to ask for access.
describe("pricing page copy", () => {
  const page = marketingPages.find(
    (candidate): candidate is PricingPage => candidate.kind === "pricing",
  );

  it("exists and leads with free beta, paid plans unavailable", () => {
    expect(page).toBeDefined();
    expect(page?.path).toBe("/pricing");
    expect(page?.lead.toLowerCase()).toContain("free beta");
    expect(page?.lead.toLowerCase()).toContain("paid plans are not available yet");
    expect(page?.lead.toLowerCase()).toContain("no paid checkout");
    expect(page?.lead.toLowerCase()).toContain("no payment details are collected");
  });

  it("offers only the free beta, requested through contact or email", () => {
    expect(page?.plans).toHaveLength(1);
    expect(page?.plans[0]?.name.toLowerCase()).toContain("free beta");
    expect(page?.plans[0]?.price).toBe("Free");
    expect(page?.plans[0]?.cta).toEqual({ label: "Request access", to: "/contact" });
    const copy = JSON.stringify(page);
    expect(copy).toContain("founder@oraone.in");
    expect(copy.toLowerCase()).toContain("request beta access through the contact page");
  });

  it("invents no prices and promises no checkout", () => {
    const copy = JSON.stringify(page);
    expect(copy).not.toMatch(/[₹$€£]\s?\d/);
    expect(copy).not.toMatch(/\b\d+(\.\d+)?\s*(\/month|per month|\/year|per year|per seat)\b/i);
    expect(copy.toLowerCase()).not.toMatch(
      /buy now|subscribe now|pay now|start (a )?free trial|card required|checkout (now|today)|upgrade now/,
    );
    // Any mention of checkout must be the honest negation.
    for (const match of copy.toLowerCase().matchAll(/[^."]*checkout[^."]*/g)) {
      expect(match[0]).toMatch(/\bno\b|\bnot\b/);
    }
  });

  it("keeps the rendered pricing template honest too", () => {
    const source = readFileSync(
      path.resolve(__dirname, "../components/site/templates-more.tsx"),
      "utf8",
    );
    const start = source.indexOf("function PricingTemplate");
    const end = source.indexOf("function DocsTemplate");
    expect(start).toBeGreaterThanOrEqual(0);
    expect(end).toBeGreaterThan(start);
    const template = source.slice(start, end);
    expect(template).toContain("Request access");
    expect(template).toContain("CONTACT_EMAIL");
    expect(template.toLowerCase()).toContain("paid plans are not yet available");
    expect(template).not.toMatch(/[₹$€£]\s?\d/);
    expect(template.toLowerCase()).not.toMatch(/buy now|subscribe now|pay now|free trial/);
  });
});
