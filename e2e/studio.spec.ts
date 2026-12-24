import type { Locator } from "@playwright/test";
import { expect, test } from "./fixtures";
import {
  expectNoHorizontalScroll,
  waitForHydration,
  MOCK_CONVERSATION_ID,
  MOCK_AGENT_ID,
  mockStudioApi,
  trackPageErrors,
} from "./product-support";

// Signed-in Studio pages. Every /api request is answered by the mock in
// e2e/product-support.ts, so no real account, session or backend data is used.

// OraOne OS hub at /studio and the four channel setup pages. The mock has no assistant by default,
// so website chat reads "Not connected yet"; WhatsApp, voice and Instagram are roadmap channels
// and must read "Coming soon", never as channels that can be connected today. The connected case
// overrides only the two reads it needs.
const HUB_AREAS = [
  "Website chat",
  "AI Voice",
  "WhatsApp",
  "Instagram",
  "Omnichannel inbox",
  "AI Studio",
  "Marketing",
  "Marketplace",
  "Integrations",
  "Calls",
];

test.describe("OraOne OS hub and channel setup", () => {
  test.beforeEach(async ({ page }) => {
    await mockStudioApi(page);
  });

  test("/studio shows the hub with one card per product area and no horizontal scroll", async ({
    page,
  }) => {
    const errors = trackPageErrors(page);

    await page.goto("/studio");
    await waitForHydration(page);

    await expect(
      page.getByRole("heading", { level: 1, name: /Good (morning|afternoon|evening)/ }),
    ).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "Product areas" })).toBeVisible();
    for (const name of HUB_AREAS) {
      await expect(page.getByRole("heading", { level: 3, name, exact: true })).toBeVisible();
    }
    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("hub reports Coming soon for roadmap channels when there is no assistant", async ({
    page,
  }) => {
    await page.goto("/studio");
    await waitForHydration(page);

    for (const name of ["WhatsApp", "AI Voice", "Instagram"]) {
      const card = page
        .getByRole("article")
        .filter({ has: page.getByRole("heading", { level: 3, name, exact: true }) });
      await expect(card.getByText("Coming soon", { exact: true })).toBeVisible();
      await expect(card.getByText("Not connected yet", { exact: true })).toHaveCount(0);
    }
    const whatsapp = page
      .getByRole("article")
      .filter({ has: page.getByRole("heading", { level: 3, name: "WhatsApp", exact: true }) });
    await expect(whatsapp.getByRole("link", { name: /WhatsApp/ })).toHaveAttribute(
      "href",
      "/studio/channels/whatsapp",
    );
    await expect(page.getByText("Live", { exact: true })).toHaveCount(0);
  });

  test("hub shows Connected for website chat when the chat channel is active", async ({ page }) => {
    await page.route(
      (url) => url.pathname === "/api/agents",
      (route) =>
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [
              {
                id: MOCK_AGENT_ID,
                name: "Mock Assistant",
                description: "Customer support",
                system_prompt: null,
              },
            ],
            total: 1,
          }),
        }),
    );
    await page.route(
      (url) => url.pathname === `/api/agents/${MOCK_AGENT_ID}/channels`,
      (route) =>
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            agent_id: MOCK_AGENT_ID,
            agent_name: "Mock Assistant",
            items: [
              { channel: "chat", enabled: true, status: "active", label: "Website Chat" },
              { channel: "widget", enabled: true, status: "active", label: "Website Widget" },
            ],
          }),
        }),
    );

    await page.goto("/studio");
    await waitForHydration(page);

    const website = page
      .getByRole("article")
      .filter({ has: page.getByRole("heading", { level: 3, name: "Website chat", exact: true }) });
    await expect(website.getByText("Connected", { exact: true })).toBeVisible();
    await expect(website.getByRole("link", { name: "Open Website chat" })).toBeVisible();
    // Roadmap channels stay Coming soon even when website chat is connected.
    const voice = page
      .getByRole("article")
      .filter({ has: page.getByRole("heading", { level: 3, name: "AI Voice", exact: true }) });
    await expect(voice.getByText("Coming soon", { exact: true })).toBeVisible();
    await expect(voice.getByText("Not connected yet", { exact: true })).toHaveCount(0);
  });

  test("the navigation shows the plain-language groups and keeps every studio route reachable", async ({
    page,
  }) => {
    await page.goto("/studio");
    await waitForHydration(page);

    const width = page.viewportSize()?.width ?? 1280;
    let nav: Locator;
    if (width < 1024) {
      // Below lg the full navigation lives in a sheet: the header Menu button
      // on phones, the bottom navigation's More button on tablets.
      await page.getByRole("button", { name: width < 768 ? "Menu" : "More" }).click();
      nav = page.getByRole("navigation", { name: "All studio sections" });
    } else {
      nav = page.getByRole("navigation", { name: "Studio sections" });
    }

    for (const group of ["Start here", "Customers", "More channels", "Grow", "Settings"]) {
      await expect(nav.getByRole("region", { name: group })).toBeVisible();
    }
    await expect(nav.getByRole("link", { name: "WhatsApp" })).toHaveAttribute(
      "href",
      "/studio/channels/whatsapp",
    );
    await expect(nav.getByRole("link", { name: "Assistants" })).toHaveAttribute(
      "href",
      "/studio/assistants",
    );
    await expect(nav.getByRole("link", { name: "Account" })).toHaveAttribute(
      "href",
      "/studio/account",
    );
    await expectNoHorizontalScroll(page);
  });

  for (const channel of [
    { slug: "website-chat", title: "Website chat" },
    { slug: "whatsapp", title: "WhatsApp" },
    { slug: "instagram", title: "Instagram" },
    { slug: "voice", title: "AI Voice" },
  ]) {
    test(`/studio/channels/${channel.slug} shows its setup state without horizontal scroll`, async ({
      page,
    }) => {
      const errors = trackPageErrors(page);

      await page.goto(`/studio/channels/${channel.slug}`);
      await waitForHydration(page);

      if (channel.slug === "website-chat") {
        await expect(page.getByRole("heading", { level: 2, name: "What you need" })).toBeVisible();
        await expect(page.getByRole("heading", { level: 2, name: "What is done" })).toBeVisible();
        await expect(page.getByRole("heading", { level: 2, name: "What is next" })).toBeVisible();
      } else {
        await expect(page.getByRole("heading", { level: 1, name: channel.title })).toBeVisible();
        await expect(page.getByText("Coming soon", { exact: true }).first()).toBeVisible();
        await expect(
          page.getByRole("heading", { level: 2, name: "What you will need when it launches" }),
        ).toBeVisible();
      }
      await expectNoHorizontalScroll(page);
      expect(errors, "no uncaught page errors").toEqual([]);
    });
  }

  test("an unknown channel name shows a plain message instead of a blank page", async ({
    page,
  }) => {
    await page.goto("/studio/channels/fax");
    await waitForHydration(page);

    await expect(page.getByText("This setup page doesn't exist.")).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});

test.describe("studio with mocked API", () => {
  test.beforeEach(async ({ page }) => {
    await mockStudioApi(page);
  });

  const PAGES: Array<{ path: string; heading: string }> = [
    { path: "/studio/assistants", heading: "Your assistants" },
    { path: "/studio/inbox", heading: "Front Desk Inbox" },
    { path: "/studio/leads", heading: "Leads" },
    { path: "/studio/team", heading: "Team" },
    { path: "/studio/billing", heading: "Billing" },
    { path: "/studio/calls", heading: "Calls" },
    { path: "/studio/workflows", heading: "Workflows" },
  ];

  for (const entry of PAGES) {
    test(`${entry.path} renders its main heading without horizontal scroll`, async ({ page }) => {
      const errors = trackPageErrors(page);

      await page.goto(entry.path);
      await waitForHydration(page);

      await expect(page.getByRole("heading", { level: 1, name: entry.heading })).toBeVisible();
      await expectNoHorizontalScroll(page);
      expect(errors, "no uncaught page errors").toEqual([]);
    });
  }

  test("inbox offers the channel filter", async ({ page }) => {
    // The filter is only rendered once there is at least one conversation,
    // so this test returns one fake conversation from the mock.
    await page.unroute("**/api/**");
    await mockStudioApi(page, {
      conversations: [
        {
          id: MOCK_CONVERSATION_ID,
          agent_id: MOCK_AGENT_ID,
          channel: "chat",
          title: "Mock visitor question",
          status: "open",
          created_at: "2026-10-01T00:00:00Z",
          updated_at: "2026-10-01T00:00:00Z",
          last_message_at: "2026-10-01T00:00:00Z",
          is_archived: false,
        },
      ],
    });

    await page.goto("/studio/inbox");
    await waitForHydration(page);

    const filter = page.getByLabel("Filter by channel");
    await expect(filter).toBeVisible();
    await expect(filter).toHaveValue("");
    await expect(page.getByRole("option", { name: "All channels" })).toBeAttached();
  });

  test("inbox thread is three-pane on desktop and stacks without overflow", async ({ page }) => {
    const errors = trackPageErrors(page);
    await page.unroute("**/api/**");
    await mockStudioApi(page, {
      conversations: [
        {
          id: MOCK_CONVERSATION_ID,
          agent_id: MOCK_AGENT_ID,
          channel: "chat",
          title: "Mock visitor question",
          status: "open",
          created_at: "2026-10-01T00:00:00Z",
          updated_at: "2026-10-01T00:00:00Z",
          last_message_at: "2026-10-01T00:00:00Z",
          is_archived: false,
        },
        {
          id: "00000000-0000-4000-8000-0000000000c2",
          agent_id: MOCK_AGENT_ID,
          channel: "chat",
          title: "Mock price question",
          status: "qualified",
          created_at: "2026-09-30T00:00:00Z",
          updated_at: "2026-09-30T00:00:00Z",
          last_message_at: "2026-09-30T00:00:00Z",
          is_archived: false,
        },
      ],
    });
    const width = page.viewportSize()?.width ?? 1280;

    await page.goto("/studio/inbox");
    await waitForHydration(page);
    await expect(page.getByRole("heading", { level: 1, name: "Front Desk Inbox" })).toBeVisible();
    if (width >= 1280) {
      const rail = page.getByRole("complementary", { name: "Inbox summary" });
      await expect(rail).toBeVisible();
      await expect(rail.getByText("Waiting longest")).toBeVisible();
    }
    await expectNoHorizontalScroll(page);

    await page.goto(`/studio/inbox/${MOCK_CONVERSATION_ID}`);
    await waitForHydration(page);
    await expect(
      page.getByRole("heading", { level: 1, name: "Mock visitor question" }),
    ).toBeVisible();
    await expect(page.getByText("Do you deliver on Sunday?")).toBeVisible();
    const details = page.getByRole("complementary", { name: "Conversation details" });
    await expect(details).toBeVisible();
    await expect(details.getByRole("heading", { name: "Details" })).toBeVisible();
    if (width >= 1280) {
      const nav = page.getByRole("navigation", { name: "Conversations" });
      await expect(nav).toBeVisible();
      await expect(nav.getByText("Mock price question")).toBeVisible();
      const current = nav.locator('a[aria-current="page"]');
      await expect(current).toContainText("Mock visitor question");
      const box = await current.boundingBox();
      expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
    }
    for (const name of [/close conversation/i, /export markdown/i, /send reply/i]) {
      const box = await page.getByRole("button", { name }).boundingBox();
      expect(box?.height ?? 0, `${name} touch target`).toBeGreaterThanOrEqual(44);
    }
    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("account page downloads the data export and gates account deletion", async ({ page }) => {
    const errors = trackPageErrors(page);

    await page.goto("/studio/account");
    await waitForHydration(page);

    await expect(
      page.getByRole("heading", { level: 1, name: "Account", exact: true }),
    ).toBeVisible();
    await expect(page.getByText(/never includes secrets/)).toBeVisible();
    await expect(page.getByText(/not a claim that every copy is hard-erased/)).toBeVisible();

    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download my data (JSON)" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toBe("oraone-account-export.json");
    await expect(page.getByText(/has downloaded as oraone-account-export\.json/)).toBeVisible();

    await page.getByRole("button", { name: "Delete my account…" }).click();
    const submit = page.getByRole("button", { name: "Delete my account", exact: true });
    await expect(submit).toBeDisabled();
    await page.getByLabel("Type your account email to confirm").fill("mock.user@example.test");
    await expect(submit).toBeDisabled();
    await page.getByLabel("Type DELETE to confirm").fill("DELETE");
    await expect(submit).toBeEnabled();
    // The mock API is read-only, so the deletion itself is not submitted here;
    // confirmation, blocker and success states are covered by Vitest.

    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("leads follow-ups due filter shows the due queue and its empty state", async ({ page }) => {
    const errors = trackPageErrors(page);
    await page.goto("/studio/leads");
    await waitForHydration(page);
    const due = page.getByRole("button", { name: /Follow-ups due/ });
    await expect(due).toBeVisible();
    await expect(due).toContainText("0");
    await due.click();
    await expect(page.getByText("No follow-ups due.")).toBeVisible();
    await page.getByRole("button", { name: "View all leads" }).click();
    await expect(page.getByText("No leads yet.")).toBeVisible();
    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("analytics daily report email toggle saves through the API", async ({ page }) => {
    const errors = trackPageErrors(page);
    let saved: unknown = null;
    await page.route(
      (url) => url.pathname === "/api/analytics/daily-report/settings",
      async (route) => {
        if (route.request().method() === "PUT") {
          saved = route.request().postDataJSON();
          return route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({
              enabled: true,
              timezone: "Asia/Kolkata",
              send_hour_local: 8,
              delivery_configured: true,
            }),
          });
        }
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            enabled: false,
            timezone: "Asia/Kolkata",
            send_hour_local: 8,
            delivery_configured: true,
          }),
        });
      },
    );
    await page.goto("/studio/analytics");
    await waitForHydration(page);
    await expect(page.getByRole("heading", { name: "Daily report email" })).toBeVisible();
    const toggle = page.getByRole("switch", { name: "Email the daily report" });
    await expect(toggle).toHaveAttribute("aria-checked", "false");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-checked", "true");
    await expect(page.getByText(/Daily report email is on/)).toBeVisible();
    expect(saved).toEqual({ enabled: true, timezone: "Asia/Kolkata" });
    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("calls page shows its empty state", async ({ page }) => {
    await page.goto("/studio/calls");
    await waitForHydration(page);

    await expect(page.getByText("No call campaigns yet.")).toBeVisible();
    // The page header and the empty state both offer this action; check the one in the empty state.
    await expect(
      page
        .getByRole("region", { name: "Campaigns" })
        .getByRole("button", { name: "Create campaign from imported leads" }),
    ).toBeVisible();
  });
});
