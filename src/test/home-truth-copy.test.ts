import { describe, expect, it } from "vitest";
import { homePage } from "@/content/site/home";

// Public home copy must stay truthful: website chat is live, WhatsApp /
// voice / Telugu are Coming soon, beta is free, and no absolute outcome
// claims ("never miss", "every lead", "instantly") are made.
describe("home truth copy", () => {
  it("makes no absolute outcome claim in the hero", () => {
    const heroText = `${homePage.hero.title} ${homePage.hero.lead}`.toLowerCase();
    expect(heroText).not.toMatch(/never miss|every lead|guarantee|instantly|24\/7/);
  });

  it("labels planned channels as planned, never live", () => {
    for (const item of homePage.capabilities) {
      if (/whatsapp|telugu|voice/i.test(item.title)) {
        expect(item.status, item.title).toBe("planned");
      }
    }
  });

  it("answers the deep-FAQ basics: included, unknown answers, data, removal", () => {
    const questions = homePage.faqs.map((faq) => faq.q.toLowerCase()).join(" | ");
    expect(homePage.faqs.length).toBeGreaterThanOrEqual(10);
    expect(questions).toContain("included in the free beta");
    expect(questions).toContain("does not know");
    expect(questions).toContain("documents and customer data");
    expect(questions).toContain("pause or remove");
    const included = homePage.faqs.find((faq) => faq.q.includes("included"))?.a ?? "";
    expect(included).toContain("Coming soon");
  });
});
