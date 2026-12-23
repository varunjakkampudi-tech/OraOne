import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll } from "./product-support";

/**
 * Visual regression for the admin console and system states (Stitch seq
 * 56-65: deep teal #0F5C54 sidebar, marigold accents, warm off-white canvas).
 *
 * One project runs every viewport explicitly — desktop 1440 and 1280, tablet
 * 768, mobile 390 — so baselines are named by width and a layout break at any
 * size fails the comparison. Baselines live beside this spec in
 * visual-admin-states.spec.ts-snapshots/; recapture on Linux with
 * `bunx playwright test e2e/visual-admin-states.spec.ts --project=1280 --update-snapshots`
 * and review every changed image before committing. Update baselines only for
 * an approved design change; never widen tolerance to hide a real diff.
 *
 * Admin screens use the dev-only design preview (sample data, no sign-in, no
 * API calls), so captures are deterministic. Animations are disabled and
 * fonts are awaited before each shot; nothing dynamic is masked.
 */
const VIEWPORTS = [
  { name: "1440", width: 1440, height: 900 },
  { name: "1280", width: 1280, height: 800 },
  { name: "768", width: 768, height: 1024 },
  { name: "390", width: 390, height: 844 },
] as const;

const ADMIN_ROUTES = [
  { name: "admin-overview", path: "/admin?preview=design", heading: "Platform Overview" },
  { name: "admin-organizations", path: "/admin/organizations", heading: "Organizations" },
  { name: "admin-billing", path: "/admin/billing", heading: "Platform Billing" },
  { name: "admin-support", path: "/admin/support", heading: "Support Cases" },
  { name: "admin-monitoring", path: "/admin/monitoring", heading: "Monitoring" },
] as const;

async function stabilise(page: Page): Promise<void> {
  await page.waitForLoadState("load");
  // Hydration check with a long allowance: the dev server compiles each admin
  // route on first visit, and the splash state has no interactive element
  // until the preview or access state renders.
  await page.waitForFunction(
    () =>
      Array.from(document.querySelectorAll("button, a, input")).some((el) =>
        Object.keys(el).some((key) => key.startsWith("__reactProps")),
      ),
    undefined,
    { timeout: 120_000 },
  );
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
}

test.describe("@visual admin and system states", () => {
  // Four viewports per route on a cold dev server needs more than the default.
  test.setTimeout(240_000);
  test.beforeEach(async ({ page }, testInfo) => {
    void page;
    test.skip(
      testInfo.project.name !== "1280",
      "Every viewport is captured explicitly from the 1280 project.",
    );
  });

  for (const route of ADMIN_ROUTES) {
    test(`${route.name} matches the Stitch admin theme @visual`, async ({ page }) => {
      // Open the preview once so the flag is stored for child routes.
      await page.goto("/admin?preview=design");
      await stabilise(page);
      if (!route.path.includes("preview=design")) {
        await page.goto(route.path);
        await stabilise(page);
      }
      await expect(page.getByRole("heading", { level: 1, name: route.heading })).toBeVisible();
      for (const viewport of VIEWPORTS) {
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await page.evaluate(() => window.scrollTo(0, 0));
        await expectNoHorizontalScroll(page);
        await expect(page).toHaveScreenshot(`${route.name}-${viewport.name}.png`, {
          fullPage: false,
          animations: "disabled",
          stylePath: "e2e/visual.css",
        });
      }
    });
  }

  test("404 state matches the Stitch errors board @visual", async ({ page }) => {
    await page.goto("/this-page-does-not-exist");
    await stabilise(page);
    await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
    // The only support contact shown is the confirmed monitored mailbox.
    await expect(page.getByRole("link", { name: "founder@oraone.in" })).toBeVisible();
    await expect(page.getByText("support@oraone.in")).toHaveCount(0);
    for (const viewport of VIEWPORTS) {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await expectNoHorizontalScroll(page);
      await expect(page).toHaveScreenshot(`state-404-${viewport.name}.png`, {
        fullPage: false,
        animations: "disabled",
        stylePath: "e2e/visual.css",
      });
    }
  });

  test("admin access gate shows the sign-in state @visual", async ({ page }) => {
    await page.route("**/api/**", async (route) => {
      const url = new URL(route.request().url());
      if (!url.pathname.startsWith("/api/")) return route.continue();
      return route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Sign in required." }),
      });
    });
    await page.goto("/admin");
    await stabilise(page);
    await expect(
      page.getByRole("heading", { name: "Sign in to open the Admin Console" }),
    ).toBeVisible();
    for (const viewport of VIEWPORTS) {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await expectNoHorizontalScroll(page);
      await expect(page).toHaveScreenshot(`state-admin-access-${viewport.name}.png`, {
        fullPage: false,
        animations: "disabled",
        stylePath: "e2e/visual.css",
      });
    }
  });

  test("offline banner appears when the connection drops", async ({ page, context }) => {
    await page.goto("/this-page-does-not-exist");
    await stabilise(page);
    await context.setOffline(true);
    await expect(page.getByText(/You.re offline\. Changes will not save/)).toBeVisible();
    await context.setOffline(false);
    await expect(page.getByText(/You.re offline\. Changes will not save/)).toHaveCount(0);
  });
});
