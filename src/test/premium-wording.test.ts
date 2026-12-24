import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { sections } from "@/components/oraone/admin-sections";
import { homePage } from "@/content/site/home";
import { SITE_PAGES } from "@/content/site/index";
import { PAGE_DESCRIPTIONS } from "@/lib/oraone";

// Production wording guard: public copy says "free beta" (sign-up is open),
// never "early access" or access-by-request, and makes no invented claims
// about training, setup time, plans or customer behaviour.
describe("premium production wording", () => {
  // Search/social descriptions and llms.txt are public copy too: the same
  // banned phrases once survived there ("trained on your", "built so far",
  // "no public release yet") while page bodies were already fixed.
  const publicCopy = (
    JSON.stringify([SITE_PAGES, homePage, PAGE_DESCRIPTIONS]) +
    readFileSync(path.resolve(__dirname, "../../public/llms.txt"), "utf8")
  ).toLowerCase();

  it.each([
    "early access",
    "request beta access",
    "requesting access",
    "trained on your",
    "rough edges",
    "built so far",
    "most owners",
    "one short sitting",
    "your plan decides",
    "free trial",
    "no public releases yet",
    "no public release yet",
    "no public release has been published yet",
  ])("public copy never says %s", (phrase) => {
    expect(publicCopy).not.toContain(phrase);
  });

  it("keeps WhatsApp, voice and Telugu labelled coming soon on the home page", () => {
    for (const item of homePage.capabilities) {
      if (/whatsapp|telugu|voice/i.test(item.title)) {
        expect(item.status, item.title).toBe("planned");
      }
    }
    expect(publicCopy).toContain("coming soon");
  });

  it("admin navigation has no early-access or approval-queue wording", () => {
    const names = sections.map((section) => section.name.toLowerCase()).join(" | ");
    expect(names).not.toContain("early access");
    expect(names).not.toContain("access queue");
    expect(names).toContain("beta feature flags");
  });

  it("pricing notify captures through the newsletter endpoint, not mailto", () => {
    const source = readFileSync(
      path.resolve(__dirname, "../components/site/templates-more.tsx"),
      "utf8",
    );
    expect(source).toContain("subscribeNewsletter");
    expect(source).not.toContain("window.location.href = `mailto:");
    expect(source.toLowerCase()).not.toContain("early access");
  });
});
