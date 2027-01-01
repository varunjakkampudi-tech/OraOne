import type { BrowserContext, Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { waitForAppReady } from "./helpers";
import { expectNoHorizontalScroll, trackPageErrors } from "./product-support";

/**
 * Real-backend super-admin journey: seeded platform admin -> console gate ->
 * live console pages -> support-ticket workflow, with the refusal paths
 * (signed out, ordinary user) proven on the way. Nothing is mocked; every
 * step talks to a real OraOne backend through the web origin's /api proxy.
 *
 * This spec is NOT part of the default `npm run test:e2e` run. It runs with
 * the real-backend journey config, in the same CI job as journey.spec.ts:
 *
 *   E2E_REAL_BACKEND=1 \
 *   E2E_ADMIN_PASSWORD=<seeded admin password> \
 *   E2E_DEV_PASSWORD=<seeded dev-user password> \
 *     bunx playwright test --config e2e/journey.config.ts --project=1280
 *
 * Services it needs:
 *   1. Postgres (pgvector) + Redis, migrated (`alembic upgrade head`).
 *   2. The backend in ENVIRONMENT=development with
 *      ALLOW_DEV_PASSWORD_LOGIN=true on the /api proxy target
 *      (API_PROXY_TARGET, default http://localhost:8000). Dev password
 *      sign-in is refused in every other environment, so this journey can
 *      never sign in to a server.
 *   3. The seeded development accounts (`backend/scripts/seed_dev_users.py`,
 *      which itself refuses unless ENVIRONMENT is exactly development):
 *      admin@oraone.in (super_admin) and dev@oraone.in (ordinary user).
 *      Their passwords come from SEED_ADMIN_PASSWORD / SEED_DEV_PASSWORD at
 *      seed time and are passed to this spec as E2E_ADMIN_PASSWORD /
 *      E2E_DEV_PASSWORD. No password is committed; CI generates a fresh
 *      random pair per run. E2E_ADMIN_EMAIL / E2E_DEV_EMAIL override the
 *      seeded addresses if a local seed used different ones.
 *   4. The web dev server (Playwright starts it, or E2E_BASE_URL).
 *
 * Fail-closed rules:
 *   - Without E2E_REAL_BACKEND=1 and E2E_ADMIN_PASSWORD every test skips
 *     with the reason — a skip here never means the journey passed.
 *   - If the journey is enabled but E2E_BASE_URL points at a non-local host
 *     the run fails loudly instead of skipping: seeded development
 *     credentials must never be sent to a deployed origin.
 *
 * The admin steps share one browser context on purpose: they are one
 * signed-in session. The signed-out and ordinary-user checks use their own
 * contexts so they cannot inherit the admin session.
 */

const ENABLED = process.env["E2E_REAL_BACKEND"] === "1";
const ADMIN_EMAIL = process.env["E2E_ADMIN_EMAIL"] ?? "admin@oraone.in";
const ADMIN_PASSWORD = process.env["E2E_ADMIN_PASSWORD"] ?? "";
const DEV_EMAIL = process.env["E2E_DEV_EMAIL"] ?? "dev@oraone.in";
const DEV_PASSWORD = process.env["E2E_DEV_PASSWORD"] ?? "";
const BASE_URL = process.env["E2E_BASE_URL"] ?? "http://localhost:5173";
const SKIP_REASON =
  "Seeded-admin journey needs E2E_REAL_BACKEND=1 and E2E_ADMIN_PASSWORD for the " +
  "account seeded by backend/scripts/seed_dev_users.py, plus a development " +
  "backend with ALLOW_DEV_PASSWORD_LOGIN=true. See the header of " +
  "e2e/admin-journey.spec.ts.";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

const stamp = Date.now();
const TICKET_NAME = `Admin Journey Visitor ${stamp}`;
const TICKET_EMAIL = `admin-journey-${stamp}@example.com`;

let adminContext: BrowserContext | undefined;
let adminPage: Page | undefined;
let ticketId = "";

function requireLocalBaseUrl(): void {
  const host = new URL(BASE_URL).hostname;
  if (!LOCAL_HOSTS.has(host)) {
    throw new Error(
      `Refusing to run the seeded-admin journey against non-local host "${host}". ` +
        "Seeded development credentials are for a local development backend only.",
    );
  }
}

async function requireJourney(): Promise<Page> {
  test.skip(!ENABLED || !ADMIN_PASSWORD, SKIP_REASON);
  requireLocalBaseUrl();
  if (!adminPage) throw new Error("Admin page was not created in beforeAll.");
  const ready = await adminPage.request
    .get("/api/health/ready", { timeout: 5_000 })
    .then((health) => health.ok())
    .catch(() => false);
  test.skip(!ready, `Backend is not reachable/ready via /api/health/ready. ${SKIP_REASON}`);
  return adminPage;
}

async function devLogin(page: Page, email: string, password: string): Promise<void> {
  const response = await page.request.post("/api/auth/dev-login", {
    data: { email, password },
  });
  expect(
    response.status(),
    "dev sign-in must succeed; seed with backend/scripts/seed_dev_users.py and " +
      "run the backend with ENVIRONMENT=development and ALLOW_DEV_PASSWORD_LOGIN=true",
  ).toBe(200);
  // Sign-in also provisions the account's organization and workspace.
  const identity = await page.request.get("/api/auth/identity");
  expect(identity.status(), "identity must be provisioned after sign-in").toBe(200);
}

test.describe.serial("seeded super-admin journey (real backend)", () => {
  test.beforeAll(async ({ browser }) => {
    test.skip(!ENABLED || !ADMIN_PASSWORD, SKIP_REASON);
    requireLocalBaseUrl();
    adminContext = await browser.newContext({ baseURL: BASE_URL });
    adminPage = await adminContext.newPage();
  });

  test.afterAll(async () => {
    await adminContext?.close();
  });

  test("signed-out requests are refused and the console asks for sign-in", async ({ browser }) => {
    await requireJourney();
    const context = await browser.newContext({ baseURL: BASE_URL });
    try {
      const page = await context.newPage();
      for (const path of [
        "/api/super-admin/overview",
        "/api/super-admin/users",
        "/api/super-admin/administrators",
        "/api/super-admin/contact-submissions",
        "/api/super-admin/slo",
        "/api/super-admin/legal",
        "/api/super-admin/retention",
        "/api/super-admin/invoices",
        "/api/super-admin/invoices/export.csv",
        "/api/super-admin/analytics/cohorts",
      ]) {
        const response = await page.request.get(path);
        expect(response.status(), `${path} must refuse signed-out requests`).toBe(401);
      }

      await page.goto("/admin");
      await waitForAppReady(page);
      await expect(
        page.getByRole("heading", { name: "Sign in to open the Admin Console" }),
      ).toBeVisible();
      await expect(
        page.getByText("not signed in, no admin permissions", { exact: false }),
      ).toHaveCount(0);
    } finally {
      await context.close();
    }
  });

  test("an ordinary seeded user is refused by the API and the console gate", async ({
    browser,
  }) => {
    await requireJourney();
    test.skip(
      !DEV_PASSWORD,
      "Set E2E_DEV_PASSWORD to the seeded dev user's password to run the refusal check.",
    );
    const context = await browser.newContext({ baseURL: BASE_URL });
    try {
      const page = await context.newPage();
      await devLogin(page, DEV_EMAIL, DEV_PASSWORD);

      const me = await page.request.get("/api/auth/me");
      expect(me.status()).toBe(200);
      expect((await me.json()).platform_role).toBe("user");

      for (const path of ["/api/super-admin/overview", "/api/super-admin/users"]) {
        const response = await page.request.get(path);
        expect(response.status(), `${path} must refuse ordinary users`).toBe(403);
      }

      await page.goto("/admin");
      await waitForAppReady(page);
      await expect(
        page.getByRole("heading", { name: "Admin Console is restricted" }),
      ).toBeVisible();
    } finally {
      await context.close();
    }
  });

  test("the seeded admin signs in and the console opens on live data", async () => {
    const page = await requireJourney();
    const errors = trackPageErrors(page);

    await devLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);

    const me = await page.request.get("/api/auth/me");
    expect(me.status()).toBe(200);
    const profile = await me.json();
    expect(profile.email).toBe(ADMIN_EMAIL);
    expect(profile.platform_role).toBe("super_admin");

    await page.goto("/admin");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1, name: "Admin Overview" })).toBeVisible();
    // Live mode, never the labelled sample-data preview.
    await expect(
      page.getByText("not signed in, no admin permissions", { exact: false }),
    ).toHaveCount(0);
    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("directory, SLO and legal endpoints answer with honest shapes", async () => {
    const page = await requireJourney();

    const overview = await page.request.get("/api/super-admin/overview");
    expect(overview.status()).toBe(200);

    const users = await page.request.get(
      `/api/super-admin/users?limit=50&offset=0&q=${encodeURIComponent(ADMIN_EMAIL)}`,
    );
    expect(users.status()).toBe(200);
    const userList = await users.json();
    const adminRow = (userList.items as Array<Record<string, unknown>>).find(
      (row) => row["email"] === ADMIN_EMAIL,
    );
    expect(adminRow, "seeded admin must appear in the user directory").toBeTruthy();
    expect(adminRow?.["role"]).toBe("super_admin");
    // Identity and state only — credential material never leaves the server.
    expect(adminRow).not.toHaveProperty("password_hash");
    expect(adminRow).not.toHaveProperty("auth_subject");

    const administrators = await page.request.get(
      "/api/super-admin/administrators?limit=50&offset=0",
    );
    expect(administrators.status()).toBe(200);
    const adminList = await administrators.json();
    expect(
      (adminList.items as Array<Record<string, unknown>>).some(
        (row) => row["email"] === ADMIN_EMAIL,
      ),
      "seeded admin must appear in the administrator directory",
    ).toBe(true);

    const slo = await page.request.get("/api/super-admin/slo");
    expect(slo.status()).toBe(200);
    const sloBody = await slo.json();
    expect(sloBody.targets.availability_target_pct).toBe(99.5);
    expect(sloBody.windows).toHaveLength(3);
    for (const window of sloBody.windows as Array<Record<string, unknown>>) {
      expect(["met", "breached", "no_data", "unavailable"]).toContain(window["status"]);
      if (window["status"] === "no_data") {
        // An empty window is no data, never a fabricated 100%.
        expect(window["availability_pct"]).toBeNull();
      }
    }

    const invoices = await page.request.get("/api/super-admin/invoices?limit=50&offset=0");
    expect(invoices.status()).toBe(200);
    const invoicesBody = await invoices.json();
    expect(Array.isArray(invoicesBody.items)).toBe(true);
    expect(invoicesBody.total).toBeGreaterThanOrEqual(invoicesBody.items.length);
    expect(invoicesBody.export_cap).toBe(1000);
    // Provider identifiers and hosted invoice URLs never leave the server.
    expect(JSON.stringify(invoicesBody)).not.toContain("stripe_invoice_id");
    expect(JSON.stringify(invoicesBody)).not.toContain("hosted_url");

    const invoicesExport = await page.request.get("/api/super-admin/invoices/export.csv");
    expect(invoicesExport.status()).toBe(200);
    expect(invoicesExport.headers()["content-type"]).toContain("text/csv");
    expect(["true", "false"]).toContain(invoicesExport.headers()["x-invoice-export-truncated"]);
    expect(await invoicesExport.text()).toContain("number,organization,organization_id");

    const cohorts = await page.request.get("/api/super-admin/analytics/cohorts?weeks=4");
    expect(cohorts.status()).toBe(200);
    const cohortsBody = await cohorts.json();
    expect(cohortsBody.weeks).toBe(4);
    expect(cohortsBody.cohorts).toHaveLength(4);
    expect(cohortsBody.funnel.stages).toHaveLength(4);
    // Acquisition channel is not recorded at signup; never invented.
    expect(cohortsBody.acquisition_channel.recorded).toBe(false);
    for (const cohort of cohortsBody.cohorts as Array<Record<string, unknown>>) {
      expect(cohort["signups"] as number).toBeGreaterThanOrEqual(0);
      for (const cell of cohort["retention"] as Array<Record<string, unknown>>) {
        expect(cell["active_organizations"] as number).toBeLessThanOrEqual(
          cohort["signups"] as number,
        );
      }
    }

    const legal = await page.request.get("/api/super-admin/legal");
    expect(legal.status()).toBe(200);
    const legalBody = await legal.json();
    expect(legalBody).toHaveProperty("documents");
    expect(legalBody).toHaveProperty("accounts_with_consent_records");

    const retention = await page.request.get("/api/super-admin/retention");
    expect(retention.status()).toBe(200);
    const retentionBody = await retention.json();
    expect(retentionBody.targets).toHaveLength(6);
    // Latest recorded prune pass: an object once a pass has recorded
    // itself, null before that — never a guessed time.
    expect("last_prune" in retentionBody).toBe(true);
    if (retentionBody.last_prune !== null) {
      expect(typeof retentionBody.last_prune.finished_at).toBe("string");
      expect(retentionBody.last_prune.total_removed).toBeGreaterThanOrEqual(0);
    }
    for (const target of retentionBody.targets as Array<Record<string, unknown>>) {
      expect(["awaiting_prune", "within_window"]).toContain(target["state"]);
      expect(target["eligible_records"] as number).toBeLessThanOrEqual(
        target["total_records"] as number,
      );
    }
  });

  test("console pages render live panels for users, monitoring, legal and support", async () => {
    const page = await requireJourney();
    const errors = trackPageErrors(page);

    await page.goto("/admin/users");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1, name: "Users" })).toBeVisible();
    await expect(page.getByText(ADMIN_EMAIL).first()).toBeVisible();

    await page.goto("/admin/monitoring");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1, name: "Monitoring Health" })).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 2, name: "Availability & latency targets (SLO)" }),
    ).toBeVisible();

    await page.goto("/admin/legal");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1, name: "Legal & Privacy" })).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 2, name: "Operational record retention" }),
    ).toBeVisible();

    await page.goto("/admin/analytics");
    await waitForAppReady(page);
    await expect(
      page.getByRole("heading", { level: 3, name: "Cohorts, retention and activation" }),
    ).toBeVisible();
    await expect(page.getByText(/Acquisition channel is not recorded/)).toBeVisible();

    await page.goto("/admin/billing");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 2, name: "Invoice records" })).toBeVisible();

    await page.goto("/admin/support");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1, name: "Support Queue" })).toBeVisible();

    await expectNoHorizontalScroll(page);
    expect(errors, "no uncaught page errors").toEqual([]);
  });

  test("a public contact submission flows through the ticket workflow", async () => {
    const page = await requireJourney();

    const submitted = await page.request.post("/api/contact", {
      data: {
        name: TICKET_NAME,
        email: TICKET_EMAIL,
        message: "Seeded-admin journey ticket. Please ignore.",
        type: "contact",
      },
    });
    expect(submitted.status(), "public contact submission must be accepted").toBe(200);

    const listed = await page.request.get(
      `/api/super-admin/contact-submissions?limit=50&offset=0&q=${encodeURIComponent(TICKET_EMAIL)}`,
    );
    expect(listed.status()).toBe(200);
    const listBody = await listed.json();
    const ticket = (listBody.items as Array<Record<string, unknown>>).find(
      (row) => row["email"] === TICKET_EMAIL,
    );
    expect(ticket, "submitted ticket must appear in the support queue").toBeTruthy();
    expect(ticket?.["ticket_status"]).toBe("new");
    ticketId = String(ticket?.["id"] ?? "");
    expect(ticketId).not.toBe("");

    const started = await page.request.post(
      `/api/super-admin/contact-submissions/${ticketId}/start`,
    );
    expect(started.status()).toBe(200);
    const startedBody = await started.json();
    expect(startedBody.ticket.ticket_status).toBe("in_progress");
    expect(startedBody.ticket.assigned_to_user_id).toBeTruthy();

    const resolved = await page.request.post(
      `/api/super-admin/contact-submissions/${ticketId}/resolve`,
      { data: { note: "Resolved by the seeded-admin journey." } },
    );
    expect(resolved.status()).toBe(200);
    expect((await resolved.json()).ticket.ticket_status).toBe("resolved");

    // The write is audit-logged like every other console action.
    const audit = await page.request.get("/api/super-admin/audit-logs?limit=25");
    expect(audit.status()).toBe(200);
    const auditBody = (await audit.json()) as Array<Record<string, unknown>>;
    expect(Array.isArray(auditBody)).toBe(true);
    expect(
      auditBody.some(
        (entry) => entry["resource"] === "support_ticket" && entry["resource_id"] === ticketId,
      ),
      "ticket transitions must appear in the audit log",
    ).toBe(true);

    await page.goto("/admin/support");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { level: 1, name: "Support Queue" })).toBeVisible();
    await expect(page.getByText(TICKET_NAME).first()).toBeVisible();
  });
});
