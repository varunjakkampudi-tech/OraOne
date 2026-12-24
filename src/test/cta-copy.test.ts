import { describe, expect, it } from "vitest";
import { PRIMARY_CTA, SECONDARY_CTA, SIGN_IN_CTA } from "@/components/site/layout";
import { marketingPages } from "@/content/site/marketing";

// Sign-up is open for the free beta (email code, no payment details);
// billing stays off, so CTAs must not promise paid plans or a trial.
describe("public CTA copy", () => {
  it("offers get-started sign-up", () => {
    expect(PRIMARY_CTA).toEqual({ label: "Get started", to: "/auth/sign-up" });
    expect(SECONDARY_CTA.label.toLowerCase()).toContain("sample");
    expect(SIGN_IN_CTA).toEqual({ label: "Sign in", to: "/auth/sign-in" });
  });

  it("keeps every page CTA consistent with the sign-up action", () => {
    for (const page of marketingPages) {
      const cta = "cta" in page ? page.cta : undefined;
      if (!cta) continue;
      expect(cta.primary, page.path).toEqual(PRIMARY_CTA);
      expect(cta.text.toLowerCase(), page.path).not.toMatch(/free trial|start free|no credit card/);
    }
  });
});
