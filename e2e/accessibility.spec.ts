import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "./fixtures";
import {
  createTestAssistant,
  deleteTestAssistant,
  signInAsDevUser,
  waitForAppReady,
} from "./helpers";

// WCAG 2.1 AA is the standard OraOne commits to. Serious and critical findings fail
// the build; moderate and minor findings are reported in the test output.
const STANDARDS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

async function auditPage(page: import("@playwright/test").Page, label: string) {
  await waitForAppReady(page);
  const results = await new AxeBuilder({ page }).withTags(STANDARDS).analyze();
  const blocking = results.violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical",
  );
  for (const v of results.violations) {
    console.log(`[a11y] ${label} ${v.impact} ${v.id}: ${v.help} (${v.nodes.length} nodes)`);
    for (const n of v.nodes) {
      console.log(
        `[a11y-node] ${label} ${n.target.join(" ")} :: ${n.html.slice(0, 60)} :: ${(n.failureSummary ?? "").replace(/s+/g, " ").slice(0, 300)}`,
      );
    }
  }
  return blocking;
}

type FocusStop = {
  tag: string;
  type: string;
  label: string;
  inHeader: boolean;
  outlineStyle: string;
  outlineWidth: string;
  boxShadow: string;
  borderColor: string;
};

/** Computed focus treatment of the element the keyboard is currently on. */
async function activeFocusStop(page: import("@playwright/test").Page): Promise<FocusStop> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    const style = el ? getComputedStyle(el) : null;
    return {
      tag: el?.tagName ?? "",
      type: el instanceof HTMLInputElement ? el.type : "",
      label: (el?.getAttribute("aria-label") ?? el?.textContent ?? "").trim().slice(0, 60),
      inHeader: Boolean(el?.closest("header")),
      outlineStyle: style?.outlineStyle ?? "",
      outlineWidth: style?.outlineWidth ?? "",
      boxShadow: style?.boxShadow ?? "",
      borderColor: style?.borderColor ?? "",
    };
  });
}

/**
 * A visible indicator is a solid outline of at least 1px, or a ring/shadow
 * that differs from the element's unfocused shadow (form fields carry a
 * resting shadow, so "some shadow" alone would mask a missing ring).
 */
function hasVisibleIndicator(stop: FocusStop, restingBoxShadow = "none"): boolean {
  const outline =
    stop.outlineStyle !== "none" &&
    stop.outlineStyle !== "hidden" &&
    Number.parseFloat(stop.outlineWidth) >= 1;
  const ring = stop.boxShadow !== "none" && stop.boxShadow !== restingBoxShadow;
  return outline || ring;
}

/** Press Tab until `match` accepts the focused element; returns every stop. */
async function tabUntil(
  page: import("@playwright/test").Page,
  match: (stop: FocusStop) => boolean,
  maxTabs = 20,
): Promise<FocusStop[]> {
  const stops: FocusStop[] = [];
  for (let i = 0; i < maxTabs; i += 1) {
    await page.keyboard.press("Tab");
    const stop = await activeFocusStop(page);
    stops.push(stop);
    if (match(stop)) return stops;
  }
  return stops;
}

test.describe("@regression accessibility (WCAG 2.1 AA)", () => {
  test("client navigation moves focus to the new page heading @regression", async ({ page }) => {
    await page.goto("/");
    await waitForAppReady(page);
    await page
      .getByRole("link", { name: /pricing/i })
      .first()
      .click();
    await expect(page).toHaveURL(/\/pricing/);
    await expect.poll(() => page.evaluate(() => document.activeElement?.tagName)).toBe("H1");
  });

  test("keyboard Tab shows a visible focus indicator on navigation and form controls @regression", async ({
    page,
  }) => {
    // Navigation: tab from the top of the home page through the header.
    // Every stop must show an indicator — the screenshot gate no longer
    // suppresses outlines beyond the route heading, and this is the
    // coverage that proves the indicator is really there.
    await page.goto("/");
    await waitForAppReady(page);
    // Collect at least two header stops: tabUntil returns on the first
    // match, so the match itself must count header stops and only accept
    // once the second one is focused.
    let headerSeen = 0;
    const navStops = await tabUntil(
      page,
      (stop) => {
        if (stop.inHeader && (stop.tag === "A" || stop.tag === "BUTTON")) {
          headerSeen += 1;
        }
        return headerSeen >= 2;
      },
      12,
    );
    const headerStops = navStops.filter((stop) => stop.inHeader);
    expect(
      headerStops.length,
      `Tab reaches header navigation (stops: ${JSON.stringify(navStops)})`,
    ).toBeGreaterThanOrEqual(2);
    for (const stop of headerStops) {
      expect(
        hasVisibleIndicator(stop),
        `visible focus indicator on header ${stop.tag} "${stop.label}" ` +
          `(outline ${stop.outlineWidth} ${stop.outlineStyle}, shadow ${stop.boxShadow})`,
      ).toBe(true);
    }

    // Form: tab to the sign-in email field and on to its submit button.
    await page.goto("/auth/sign-in");
    await waitForAppReady(page);
    const restingShadow = await page.evaluate(() => {
      const input = document.querySelector<HTMLInputElement>('input[type="email"]');
      return input ? getComputedStyle(input).boxShadow : "none";
    });
    const formStops = await tabUntil(
      page,
      (stop) => stop.tag === "INPUT" && stop.type === "email",
      20,
    );
    const emailStop = formStops[formStops.length - 1]!; // tabUntil always presses Tab at least once
    expect(
      emailStop?.type,
      `Tab reaches the email field (stops: ${JSON.stringify(formStops)})`,
    ).toBe("email");
    expect(
      hasVisibleIndicator(emailStop, restingShadow),
      `visible focus indicator on email field (outline ${emailStop.outlineWidth} ` +
        `${emailStop.outlineStyle}, shadow ${emailStop.boxShadow}, resting ${restingShadow})`,
    ).toBe(true);

    const submitStops = await tabUntil(
      page,
      (stop) => stop.tag === "BUTTON" && /email me a code/i.test(stop.label),
      6,
    );
    const submitStop = submitStops[submitStops.length - 1]!;
    expect(
      submitStop.label,
      `Tab reaches the submit button (stops: ${JSON.stringify(submitStops)})`,
    ).toMatch(/email me a code/i);
    expect(
      hasVisibleIndicator(submitStop),
      `visible focus indicator on submit button (outline ${submitStop.outlineWidth} ` +
        `${submitStop.outlineStyle}, shadow ${submitStop.boxShadow})`,
    ).toBe(true);
  });

  const publicRoutes = [
    "/",
    "/pricing",
    "/auth/sign-in",
    "/auth/sign-up",
    "/this-page-does-not-exist",
  ];

  for (const route of publicRoutes) {
    test(`public page ${route} has no serious or critical violations @regression`, async ({
      page,
    }) => {
      await page.goto(route);
      const blocking = await auditPage(page, route);
      expect(blocking.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
    });
  }

  test("studio home has no serious or critical violations @regression", async ({ page }) => {
    await signInAsDevUser(page);
    await page.goto("/studio");
    const blocking = await auditPage(page, "/studio");
    expect(blocking.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });

  test("studio inbox and leads have no serious or critical violations @regression", async ({
    page,
  }) => {
    await signInAsDevUser(page);
    for (const route of ["/studio/inbox", "/studio/leads", "/studio/knowledge"]) {
      await page.goto(route);
      const blocking = await auditPage(page, route);
      expect(
        blocking.map((v) => `${v.id}: ${v.help}`),
        route,
      ).toEqual([]);
    }
  });

  test("sample workspace and install screen have no serious or critical violations @regression", async ({
    page,
  }) => {
    await page.goto("/app");
    const sample = await auditPage(page, "/app");
    expect(sample.map((v) => `${v.id}: ${v.help}`)).toEqual([]);

    await signInAsDevUser(page);
    const agentId = await createTestAssistant(page, `A11y ${Date.now()}`);
    try {
      await page.goto(`/studio/assistants/${agentId}/install`);
      const install = await auditPage(page, "/install");
      expect(install.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
    } finally {
      await deleteTestAssistant(page, agentId);
    }
  });
});
