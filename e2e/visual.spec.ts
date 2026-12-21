import { expect, test } from "./fixtures";
import { waitForAppReady } from "./helpers";

/**
 * Screenshot comparisons for key layouts at phone (390), tablet (768) and
 * desktop (1280) widths. Baselines live in e2e/visual.spec.ts-snapshots/;
 * recapture them on Linux with
 * `bunx playwright test e2e/visual.spec.ts --update-snapshots` and review
 * every changed image before committing. A later change that moves the
 * logo, hero or navigation fails the comparison.
 *
 * Baselines are current, so no per-test pixel tolerance is allowed: the
 * default exact comparison is the gate. If wording changes, recapture the
 * baseline in the same change instead of widening a tolerance.
 */
test.describe("@visual key layouts", () => {
  test("home page layout @visual", async ({ page, isMobile }) => {
    test.skip(isMobile, "Mobile layouts are compared in their own project.");
    await page.goto("/");
    await waitForAppReady(page);
    await expect(page).toHaveScreenshot("home.png", {
      fullPage: false,
      stylePath: "e2e/visual.css",
    });
  });

  test("home page layout on phones @visual", async ({ page, isMobile }) => {
    test.skip(!isMobile, "Phone layout is compared on mobile projects only.");
    await page.goto("/");
    await waitForAppReady(page);
    await expect(page).toHaveScreenshot("home-mobile.png", {
      fullPage: false,
      stylePath: "e2e/visual.css",
    });
  });

  test("sign-in layout @visual", async ({ page, isMobile }) => {
    test.skip(isMobile, "Compared on desktop only.");
    await page.goto("/auth/sign-in");
    await waitForAppReady(page);
    await expect(page).toHaveScreenshot("sign-in.png", {
      fullPage: false,
      stylePath: "e2e/visual.css",
    });
  });

  test("sample dashboard layout @visual", async ({ page, isMobile }) => {
    test.skip(isMobile, "Compared on desktop only.");
    await page.goto("/app");
    await waitForAppReady(page);
    await expect(page).toHaveScreenshot("app-overview.png", {
      fullPage: false,
      stylePath: "e2e/visual.css",
    });
  });
});
