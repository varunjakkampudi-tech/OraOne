import { expect, test } from "./fixtures";
import { brokenImages, waitForAppReady } from "./helpers";

test.describe("@smoke core pages render", () => {
  test("home page shows the brand, hero and headline @smoke", async ({ page }) => {
    await page.goto("/");
    await waitForAppReady(page);
    await expect(page).toHaveTitle(/OraOne/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await brokenImages(page)).toEqual([]);
  });

  test("brand mark and wordmark show on the home page @smoke", async ({ page }) => {
    await page.goto("/");
    // The logo is an inline SVG mark plus the OraOne wordmark, not an <img>.
    await expect(page.getByRole("link", { name: "OraOne home" })).toBeVisible();
    await expect(page.getByText("OraOne", { exact: true }).first()).toBeVisible();
  });

  test("hero team-inbox example is shown on the home page @smoke", async ({ page }) => {
    await page.goto("/");
    const hero = page.getByLabel(/Example team inbox/i).first();
    await expect(hero).toBeVisible();
    await expect(hero.getByText("Sample data")).toBeVisible();
  });

  test("sign-in page offers the email code form @smoke", async ({ page }) => {
    await page.goto("/auth/sign-in");
    await expect(page.getByRole("textbox", { name: /email/i })).toBeVisible();
    await expect(page.getByRole("button", { name: "Email me a code" })).toBeVisible();
  });

  test("sample workspace loads @smoke", async ({ page }) => {
    await page.goto("/app");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });
});
