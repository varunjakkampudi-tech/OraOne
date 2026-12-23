import { expect, test } from "./fixtures";
import {
  expectNoHorizontalScroll,
  waitForHydration,
  mockStudioApi,
  trackPageErrors,
} from "./product-support";

// WhatsApp setup at phone width. WhatsApp is not live yet, so the page shows a
// coming-soon state instead of a connection form. Every /api request is answered
// by the shared mock, so no backend, account or provider is reached.

test.describe("WhatsApp channel settings", () => {
  test("shows the WhatsApp coming-soon state without a connection form", async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name !== "390", "Phone width (390px) only.");
    await mockStudioApi(page);
    const errors = trackPageErrors(page);

    await page.goto("/studio/channels/whatsapp");
    await waitForHydration(page);

    await expect(
      page.getByRole("heading", { level: 1, name: "WhatsApp", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 2, name: "WhatsApp is coming soon" }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 2, name: "What you will need when it launches" }),
    ).toBeVisible();
    await expect(page.getByLabel("Phone number ID", { exact: true })).toHaveCount(0);
    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });
});
