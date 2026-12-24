import { mkdirSync } from "node:fs";
import { join } from "node:path";
import type { Page, Route } from "@playwright/test";
import { expect, test } from "./fixtures";
import {
  MOCK_AGENT_ID,
  MOCK_CONVERSATION_ID,
  expectNoHorizontalScroll,
  mockStudioApi,
  trackPageErrors,
  waitForHydration,
} from "./product-support";

/**
 * Key-route layout health with populated data (not just empty states):
 * public, auth and Studio surfaces including retention/marketing, the leads
 * follow-up queue, analytics with the daily-report card and the inbox
 * thread. Runs at 390, 768 and 1280 through the shared projects.
 *
 * Checks per route: no horizontal scroll, no uncaught or console errors,
 * no visible button/link in <main> shorter than the 44px touch target, and
 * no pair of visible tab buttons overlapping each other (the retention
 * segment tabs once rendered inside an 8-column grid and crushed together
 * on phones). Set EOD_SCREENSHOTS=<dir> to also save a full-page PNG per
 * route and width for visual review; baselines are not compared here.
 */

const CUSTOMERS = [
  {
    customer_key: "email:asha@example.test",
    name: "Asha Rao",
    email: "asha.rao.a.very.long.address@example.test",
    phone: "+91 90000 00001",
    segments: ["repeat", "recent"],
    first_seen_at: "2026-09-01T10:00:00Z",
    last_activity_at: "2026-10-13T10:00:00Z",
    days_since_last_activity: 4,
    visit_count: 6,
    lead_count: 1,
    conversation_count: 3,
    booking_request_count: 2,
    confirmed_booking_count: 2,
    open_booking_request_count: 1,
    last_service_name: "Haircut and blow-dry with consultation",
    next_action: "ask_review",
    next_action_text: "Ask for a review after the latest visit.",
    do_not_contact: false,
    do_not_contact_channels: [],
    lead_ids: [],
    conversation_ids: [],
    booking_request_ids: [],
  },
  {
    customer_key: "email:ravi@example.test",
    name: "Ravi Kumar",
    email: "ravi@example.test",
    phone: null,
    segments: ["inactive"],
    first_seen_at: "2026-06-01T10:00:00Z",
    last_activity_at: "2026-08-04T10:00:00Z",
    days_since_last_activity: 74,
    visit_count: 2,
    lead_count: 1,
    conversation_count: 1,
    booking_request_count: 0,
    confirmed_booking_count: 0,
    open_booking_request_count: 0,
    last_service_name: "Haircut",
    next_action: "send_reminder",
    next_action_text: "Send a friendly reminder — no activity for 74 days.",
    do_not_contact: false,
    do_not_contact_channels: [],
    lead_ids: [],
    conversation_ids: [],
    booking_request_ids: [],
  },
  {
    customer_key: "phone:+919000000003",
    name: "Meena Iyer",
    email: null,
    phone: "+91 90000 00003",
    segments: ["repeat"],
    first_seen_at: "2026-08-01T10:00:00Z",
    last_activity_at: "2026-09-26T10:00:00Z",
    days_since_last_activity: 21,
    visit_count: 4,
    lead_count: 0,
    conversation_count: 2,
    booking_request_count: 1,
    confirmed_booking_count: 1,
    open_booking_request_count: 0,
    last_service_name: "Haircut",
    next_action: "do_not_contact",
    next_action_text: "Do not reach out — this customer asked not to be contacted.",
    do_not_contact: true,
    do_not_contact_channels: ["email", "sms"],
    lead_ids: [],
    conversation_ids: [],
    booking_request_ids: [],
  },
];

const CAMPAIGNS = [
  {
    id: "camp-1",
    project_id: "mock-workspace",
    name: "Haircut and blow-dry repeat visit reminder for regular customers",
    channel: "email",
    subject: "Time for your next visit?",
    body: "Hello, it has been a while since your last visit.",
    status: "completed",
    created_by: null,
    created_at: "2026-10-16T10:00:00Z",
    sent_count: 12,
    skipped_count: 2,
    failed_count: 0,
  },
  {
    id: "camp-2",
    project_id: "mock-workspace",
    name: "Post-visit review request",
    channel: "sms",
    subject: null,
    body: "Thank you for visiting us.",
    status: "draft",
    created_by: null,
    created_at: "2026-10-15T10:00:00Z",
    sent_count: 0,
    skipped_count: 0,
    failed_count: 0,
  },
];

const LEADS = [
  {
    id: "lead-1",
    name: "Asha Rao With A Long Name",
    email: "asha.rao.a.very.long.address@example.test",
    phone: "+91 90000 00001",
    company: "Example Salon And Spa Private Limited",
    intent: "Book a haircut this weekend",
    message: "Do you have a slot on Saturday morning?",
    source: "website_chat",
    status: "new",
    temperature: "hot",
    score: 90,
    notes: null,
    assigned_to: null,
    tags: [],
    created_at: "2026-10-16T10:00:00Z",
    updated_at: "2026-10-16T10:00:00Z",
    consent: "granted",
    next_follow_up_at: "2026-10-16T12:00:00Z",
    follow_up_due: true,
    follow_up_overdue_hours: 5,
    follow_up_action: "call_now",
    follow_up_reason: "New hot lead with a phone number.",
  },
  {
    id: "lead-2",
    name: "Ravi Kumar",
    email: "ravi@example.test",
    phone: null,
    company: null,
    intent: "Price question",
    message: null,
    source: "website_chat",
    status: "contacted",
    temperature: "warm",
    score: 55,
    notes: null,
    assigned_to: null,
    tags: [],
    created_at: "2026-10-14T10:00:00Z",
    updated_at: "2026-10-15T10:00:00Z",
    consent: null,
    next_follow_up_at: "2026-10-20T10:00:00Z",
    follow_up_due: false,
    follow_up_overdue_hours: 0,
    follow_up_action: "follow_up",
    follow_up_reason: "Waiting for a reply.",
  },
];

const CONVERSATIONS = [
  {
    id: MOCK_CONVERSATION_ID,
    agent_id: MOCK_AGENT_ID,
    channel: "chat",
    title: "Mock visitor question about Sunday delivery timings",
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
];

/** Populated answers layered over the shared mock; everything else falls through. */
async function mockPopulatedApi(page: Page): Promise<void> {
  await mockStudioApi(page, { conversations: CONVERSATIONS });
  await page.route("**/api/**", async (route: Route) => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith("/api/") || route.request().method() !== "GET") {
      return route.fallback();
    }
    const json = (body: unknown) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(body),
      });
    if (url.pathname === "/api/retention/customers") {
      const segment = url.searchParams.get("segment");
      const customers = segment ? CUSTOMERS.filter((c) => c.segments.includes(segment)) : CUSTOMERS;
      return json({
        segment,
        total: customers.length,
        counts: { all: 3, inactive: 1, repeat: 2, recent: 1 },
        truncated: false,
        customers,
      });
    }
    if (url.pathname === "/api/marketing/campaigns") return json(CAMPAIGNS);
    if (url.pathname === "/api/leads") return json(LEADS);
    if (url.pathname === "/api/leads/follow-ups") return json(LEADS);
    if (url.pathname === "/api/leads/stats") {
      return json({
        total: 2,
        new: 1,
        contacted: 1,
        qualified: 0,
        won: 0,
        lost: 0,
        hot: 1,
        warm: 1,
        cold: 0,
        conversion_rate: 0,
      });
    }
    return route.fallback();
  });
}

async function expectLayoutHealth(page: Page, path: string): Promise<void> {
  await expectNoHorizontalScroll(page);

  // Every visible button/link inside <main> keeps a 44px touch target at
  // phone/tablet widths. Desktop (lg and up) intentionally runs denser
  // controls, matching the Input and sidebar patterns. Inline text links
  // inside a paragraph are exempt (WCAG inline exception).
  const width = page.viewportSize()?.width ?? 1280;
  const smallTargets =
    width >= 1024
      ? []
      : await page.evaluate(() => {
          const main = document.querySelector("main");
          if (!main) return ["no <main> element"];
          const problems: string[] = [];
          for (const el of main.querySelectorAll<HTMLElement>("button, a[href], [role='tab']")) {
            // A switch pill is small by design; its labelled row is the 44px
            // target (clicking the label toggles it) and its hit area is padded.
            if (el.getAttribute("role") === "switch") continue;
            const style = getComputedStyle(el);
            if (style.display === "none" || style.visibility === "hidden") continue;
            const rect = el.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) continue;
            const inParagraph =
              (el.closest("p") !== null || el.closest("label") !== null) && el.tagName === "A";
            if (inParagraph) continue;
            if (rect.height < 43.5) {
              problems.push(
                `${el.tagName.toLowerCase()} "${(el.textContent ?? "").trim().slice(0, 40)}" is ${Math.round(rect.height)}px tall`,
              );
            }
          }
          return problems;
        });
  expect(smallTargets, `touch targets under 44px on ${path}`).toEqual([]);

  // Tab buttons must never overlap each other (crushed-pill regression).
  const overlaps = await page.evaluate(() => {
    const tabs = Array.from(document.querySelectorAll<HTMLElement>("[role='tab']")).filter(
      (el) => el.getBoundingClientRect().width > 0,
    );
    const problems: string[] = [];
    for (let i = 0; i < tabs.length; i += 1) {
      for (let j = i + 1; j < tabs.length; j += 1) {
        const a = tabs[i]!.getBoundingClientRect();
        const b = tabs[j]!.getBoundingClientRect();
        const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (overlapX > 1 && overlapY > 1) {
          problems.push(
            `"${tabs[i]!.textContent?.trim()}" overlaps "${tabs[j]!.textContent?.trim()}"`,
          );
        }
      }
    }
    return problems;
  });
  expect(overlaps, `overlapping tabs on ${path}`).toEqual([]);
}

const ROUTES: Array<{ path: string; heading: RegExp; slug: string }> = [
  { path: "/", heading: /front desk/i, slug: "home" },
  { path: "/pricing", heading: /pricing/i, slug: "pricing" },
  { path: "/auth/sign-in", heading: /Welcome back/, slug: "sign-in" },
  { path: "/auth/sign-up", heading: /create|sign up|get started/i, slug: "sign-up" },
  { path: "/studio", heading: /./, slug: "studio-home" },
  { path: "/studio/marketing", heading: /Retention & Loyalty/, slug: "studio-marketing" },
  { path: "/studio/leads", heading: /^Leads$/, slug: "studio-leads" },
  { path: "/studio/analytics", heading: /analytics/i, slug: "studio-analytics" },
  { path: "/studio/inbox", heading: /Front Desk Inbox/, slug: "studio-inbox" },
  {
    path: `/studio/inbox/${MOCK_CONVERSATION_ID}`,
    heading: /Mock visitor question/,
    slug: "studio-inbox-thread",
  },
];

test.describe("key routes layout health (populated)", () => {
  for (const route of ROUTES) {
    test(`${route.path} fits without overflow, clipping or console errors`, async ({
      page,
    }, testInfo) => {
      await mockPopulatedApi(page);
      const errors = trackPageErrors(page);
      const consoleErrors: string[] = [];
      page.on("console", (message) => {
        if (message.type() !== "error") return;
        const text = message.text();
        if (text.includes("called use() to suspend")) return;
        consoleErrors.push(text);
      });

      await page.goto(route.path, { waitUntil: "load", timeout: 90_000 });
      await waitForHydration(page);
      await expect(
        page.getByRole("heading", { level: 1, name: route.heading }).first(),
      ).toBeVisible();
      // Let populated lists settle before measuring.
      await page.waitForTimeout(750);

      await expectLayoutHealth(page, route.path);
      expect(errors, `uncaught page errors on ${route.path}`).toEqual([]);
      expect(consoleErrors, `console errors on ${route.path}`).toEqual([]);

      const screenshotDir = process.env["EOD_SCREENSHOTS"];
      if (screenshotDir) {
        mkdirSync(screenshotDir, { recursive: true });
        await page.screenshot({
          path: join(screenshotDir, `${route.slug}-${testInfo.project.name}.png`),
          fullPage: true,
        });
      }
    });
  }

  test("retention segment tabs stay readable and tappable", async ({ page }) => {
    await mockPopulatedApi(page);
    await page.goto("/studio/marketing", { waitUntil: "load", timeout: 90_000 });
    await waitForHydration(page);
    const tablist = page.getByRole("tablist", { name: "Customer groups" });
    await expect(tablist).toBeVisible();
    for (const name of [/All customers/, /Gone quiet/, /Repeat/, /Recent/]) {
      const tab = tablist.getByRole("tab", { name });
      await expect(tab).toBeVisible();
      const box = await tab.boundingBox();
      expect(box?.height ?? 0, `${name} tab height`).toBeGreaterThanOrEqual(44);
      // Label and count fit on one line inside the pill: no wrapped clipping.
      const fits = await tab.evaluate(
        (el) => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1,
      );
      expect(fits, `${name} tab text fits its pill`).toBe(true);
    }
    await tablist.getByRole("tab", { name: /Gone quiet/ }).click();
    await expect(page.getByText("Ravi Kumar")).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
