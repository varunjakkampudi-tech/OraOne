import { describe, expect, it } from "vitest";
import { legalPages } from "@/content/site/legal";
import { homePage } from "@/content/site/home";
import { SITE_PAGES } from "@/content/site/index";
import { PAGE_DESCRIPTIONS } from "@/lib/oraone";
import { STATUS_LABEL } from "@/content/site/navigation";

// Sign-up is open in the application (free beta, Resend email codes,
// published legal pages). Public wording must offer free sign-up — never
// "access by request" — and the privacy notice must state the retention
// periods the code enforces instead of leaving them unconfirmed.
describe("sign-up and retention wording", () => {
  it("never describes access as by request", () => {
    expect(STATUS_LABEL.available.toLowerCase()).not.toContain("by request");
    const copy = JSON.stringify([SITE_PAGES, homePage, PAGE_DESCRIPTIONS]).toLowerCase();
    expect(copy).not.toContain("by request");
    expect(copy).not.toContain("request access");
  });

  it("states concrete retention periods in the privacy notice", () => {
    const privacy = legalPages.find((page) => page.path === "/privacy");
    const text = JSON.stringify(privacy).toLowerCase();
    expect(text).not.toContain("being confirmed");
    expect(text).not.toContain("before this notice is final");
    expect(text).toContain("five minutes");
    expect(text).toContain("30 days");
    expect(text).toContain("14 daily");
    expect(text).toContain("without your name or email");
  });
});
