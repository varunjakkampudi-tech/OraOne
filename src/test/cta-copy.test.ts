import { describe, expect, it } from "vitest";
import { PRIMARY_CTA, SECONDARY_CTA, SIGN_IN_CTA } from "@/components/site/layout";
import { marketingPages } from "@/content/site/marketing";

// Sign-ups stay closed until the legal documents are approved and billing is
// off, so public calls to action must not promise an account or a trial.
describe("public CTA copy", () => {
  it("asks for access instead of promising sign-up", () => {
    expect(PRIMARY_CTA).toEqual({ label: "Request access", to: "/contact" });
    expect(SECONDARY_CTA.label.toLowerCase()).toContain("sample");
    expect(SIGN_IN_CTA).toEqual({ label: "Sign in", to: "/auth/sign-in" });
  });

  it("keeps every page CTA consistent with the request-access action", () => {
    for (const page of marketingPages) {
      const cta = "cta" in page ? page.cta : undefined;
      if (!cta) continue;
      expect(cta.primary, page.path).toEqual(PRIMARY_CTA);
      expect(cta.text.toLowerCase(), page.path).not.toMatch(
        /sign in|sign up|free trial|start free|no credit card/,
      );
    }
  });
});
