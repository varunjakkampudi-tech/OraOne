import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, trackPageErrors, waitForHydration } from "./product-support";

// Public marketing, docs and legal pages. Each runs at the 390, 768 and 1280
// widths defined in playwright.config.ts.
const PUBLIC_PAGES: Array<{ path: string; name: string }> = [
  { path: "/", name: "homepage" },
  { path: "/products", name: "products" },
  { path: "/pricing", name: "pricing" },
  { path: "/docs", name: "docs" },
  { path: "/contact", name: "contact" },
  { path: "/privacy", name: "privacy policy" },
  { path: "/terms", name: "terms of service" },
  { path: "/cookies", name: "cookie policy" },
];

test.describe("public site", () => {
  test("mobile site menu restores keyboard focus after dismissal", async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "1280", "Desktop uses separate public navigation.");
    await page.goto("/");
    await waitForHydration(page);
    const trigger = page.getByRole("button", { name: "Open menu" });
    const dialog = page.getByRole("dialog");
    await trigger.focus();
    await page.keyboard.press("Enter");
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).not.toBeVisible();
    await expect(trigger).toBeFocused();

    await page.keyboard.press("Enter");
    const close = dialog.getByRole("button", { name: "Close menu", exact: true });
    await close.focus();
    await page.keyboard.press("Enter");
    await expect(dialog).not.toBeVisible();
    await expect(trigger).toBeFocused();
  });

  test("narrow docs keep the mobile header and demo action reachable", async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name !== "390", "Run this explicit 320px viewport once.");
    await page.setViewportSize({ width: 320, height: 844 });
    await page.goto("/docs/webhooks");
    await waitForHydration(page);
    await expectNoHorizontalScroll(page);

    const trigger = page.getByRole("button", { name: "Open menu" });
    const box = await trigger.boundingBox();
    expect(box, "mobile menu trigger is visible").not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(320);

    await trigger.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    const demo = dialog.getByRole("link", { name: "View sample demo", exact: true });
    await expect(demo).toBeVisible();
    await expect(demo).toHaveAttribute("href", "/demo");
    await page.keyboard.press("Escape");
    await expect(dialog).not.toBeVisible();
    await expect(trigger).toBeFocused();
  });

  test("docs navigation marks only the current page", async ({ page }) => {
    await page.goto("/docs/webhooks");
    await waitForHydration(page);
    const docs = page.getByRole("complementary", { name: "Documentation" });
    const current = docs.locator('a[aria-current="page"]');
    await expect(current).toHaveText(["Webhooks"]);

    const api = docs.getByRole("link", { name: "REST API", exact: true });
    await api.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/docs\/api$/);
    await expect(current).toHaveText(["REST API"]);

    await page.goBack();
    await expect(page).toHaveURL(/\/docs\/webhooks$/);
    await expect(current).toHaveText(["Webhooks"]);
  });

  test("direct docs links keep all sidebar choices in view without sideways scrolling", async ({
    page,
  }) => {
    await page.goto("/docs/webhooks");
    await waitForHydration(page);
    const nav = page.getByRole("complementary", { name: "Documentation" }).getByRole("navigation");
    const current = nav.locator('a[aria-current="page"]');
    await expect(current).toHaveText(["Webhooks"]);
    await expect(nav.getByRole("link")).toHaveCount(8);
    await expectNoHorizontalScroll(page);

    const geometry = await nav.evaluate((element) => {
      const bounds = element.getBoundingClientRect();
      const links = Array.from(element.querySelectorAll("a"));
      return {
        left: element.scrollLeft,
        extraWidth: element.scrollWidth - element.clientWidth,
        clipped: links.filter((link) => {
          const rect = link.getBoundingClientRect();
          return rect.left < bounds.left - 1 || rect.right > bounds.right + 1;
        }).length,
      };
    });
    expect(geometry).toEqual({ left: 0, extraWidth: 0, clipped: 0 });
  });

  for (const entry of PUBLIC_PAGES) {
    test(`${entry.name} renders a heading without scroll or page errors`, async ({ page }) => {
      const errors = trackPageErrors(page);

      const response = await page.goto(entry.path);
      expect(response?.status(), `${entry.path} should load`).toBeLessThan(400);

      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
      await waitForHydration(page);
      await expectNoHorizontalScroll(page);
      expect(errors, "no uncaught page errors").toEqual([]);
    });
  }
});
