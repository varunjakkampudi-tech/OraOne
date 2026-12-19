import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { waitForAppReady } from "./helpers";

/**
 * Real-backend journey: sign-up gate -> email-code sign-in -> workspace ->
 * assistant -> knowledge -> playground (with citations) -> widget -> lead ->
 * inbox reply. Nothing here is mocked in the browser; every step talks to a
 * real OraOne backend through the web origin's /api proxy.
 *
 * This spec is NOT part of the default `npm run test:e2e` run (it is absent
 * from playwright.config.ts testMatch). Run it explicitly once the CI
 * services below exist:
 *
 *   E2E_REAL_BACKEND=1 E2E_JOURNEY_EMAIL=... E2E_OTP_MAILBOX_URL=... \
 *     bunx playwright test --config e2e/journey.config.ts --project=1280
 *
 * CI services required (none of these exist in CI yet — that is the blocker):
 *   1. Postgres (pgvector) + Redis, migrated (`alembic upgrade head`).
 *   2. The backend in ENVIRONMENT=development on the /api proxy target
 *      (API_PROXY_TARGET, default http://localhost:8000), with background
 *      workers enabled so uploaded documents are processed and embedded.
 *   3. A seeded existing account for E2E_JOURNEY_EMAIL (sign-up may be
 *      closed by the legal gate, so the journey signs in, never registers).
 *   4. Mock mail: the backend's SMTP/Resend settings point at a capture
 *      service, and E2E_OTP_MAILBOX_URL is its read API. Contract:
 *      GET {E2E_OTP_MAILBOX_URL}?email=<address> returns JSON {"code":"123456"}
 *      or plain text containing the 6-digit code, for the newest message.
 *   5. Mock OpenRouter: OPENROUTER_BASE_URL points at a stub that serves
 *      chat completions AND embeddings, answering from the supplied context
 *      (the playground step asserts a real answer plus Sources, and fails on
 *      the fallback notice). No real AI key is used.
 *   6. The web dev server (Playwright starts it, or E2E_BASE_URL).
 *
 * When the env or the backend is unavailable every test skips with the
 * reason — a skip here never means the journey passed.
 */

const ENABLED = process.env["E2E_REAL_BACKEND"] === "1";
const EMAIL = process.env["E2E_JOURNEY_EMAIL"] ?? "";
const MAILBOX_URL = process.env["E2E_OTP_MAILBOX_URL"] ?? "";
const SKIP_REASON =
  "Real-backend journey needs E2E_REAL_BACKEND=1, E2E_JOURNEY_EMAIL (seeded account) " +
  "and E2E_OTP_MAILBOX_URL (mock-mail read API), plus a seeded dev backend with mocked " +
  "OpenRouter/mail. See the header of e2e/journey.spec.ts.";

const stamp = Date.now();
const WORKSPACE_NAME = `Journey workspace ${stamp}`;
const ASSISTANT_NAME = `Journey assistant ${stamp}`;
const KB_NAME = `Journey knowledge ${stamp}`;
const LEAD_NAME = `Journey Visitor ${stamp}`;
const LEAD_EMAIL = `journey-visitor-${stamp}@example.test`;
const FACT = "Sunday delivery runs from 9 in the morning to 1 in the afternoon.";

let assistantId = "";
let conversationId = "";

async function requireJourney(page: Page): Promise<void> {
  test.skip(!ENABLED || !EMAIL || !MAILBOX_URL, SKIP_REASON);
  const ready = await page.request
    .get("/api/health/ready", { timeout: 5_000 })
    .then((health) => health.ok())
    .catch(() => false);
  test.skip(!ready, `Backend is not reachable/ready via /api/health/ready. ${SKIP_REASON}`);
}

async function readSignInCode(page: Page): Promise<string> {
  // Poll the mock mailbox; the code email may land a moment after the request.
  let code = "";
  await expect
    .poll(
      async () => {
        const url = `${MAILBOX_URL}${MAILBOX_URL.includes("?") ? "&" : "?"}email=${encodeURIComponent(EMAIL)}`;
        const response = await page.request.get(url).catch(() => null);
        if (!response?.ok()) return "";
        const body = await response.text();
        code = body.match(/\b(\d{6})\b/)?.[1] ?? "";
        return code;
      },
      { timeout: 30_000, message: "mock mailbox must deliver the sign-in code" },
    )
    .toMatch(/^\d{6}$/);
  return code;
}

test.describe.serial("real-backend journey", () => {
  test("sign-up page matches the backend legal gate", async ({ page }) => {
    await requireJourney(page);
    const legal = await page.request.get("/api/auth/legal");
    expect(legal.ok(), "legal status endpoint must answer").toBeTruthy();
    const { approved } = (await legal.json()) as { approved: boolean };

    await page.goto("/auth/sign-up");
    await waitForAppReady(page);
    if (!approved) {
      // Closed gate: the page must say so and refuse input, not fake a sign-up.
      await expect(page.getByText("Sign-ups are closed for now.")).toBeVisible();
      await expect(page.getByLabel("Email address")).toBeDisabled();
      await expect(page.getByRole("button", { name: "Email me a code" })).toBeDisabled();
    } else {
      await expect(page.getByText("Sign-ups are closed for now.")).toHaveCount(0);
      await expect(page.getByLabel("Email address")).toBeEnabled();
    }
  });

  test("sign-in with the emailed code opens the studio", async ({ page }) => {
    await requireJourney(page);
    await page.goto("/auth/sign-in");
    await waitForAppReady(page);
    await page.getByLabel("Email address").fill(EMAIL);
    await page.getByRole("button", { name: "Email me a code" }).click();
    await page.getByLabel("Sign-in code").fill(await readSignInCode(page));
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByRole("heading", { name: "OraOne OS" })).toBeVisible({
      timeout: 30_000,
    });
  });

  test("create a workspace and an assistant in it", async ({ page }) => {
    await requireJourney(page);
    await page.goto("/studio/assistants");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { name: "Your assistants" })).toBeVisible();

    await page.getByText(/Workspaces \(\d+\)/).click();
    await page.getByLabel("Name", { exact: true }).fill(WORKSPACE_NAME);
    await page.getByRole("button", { name: "Create workspace" }).click();
    await expect(
      page.getByRole("heading", { name: `Assistants in ${WORKSPACE_NAME}` }),
    ).toBeVisible({
      timeout: 30_000,
    });

    const newAssistant = page.getByRole("button", {
      name: /New assistant|Create your first assistant/,
    });
    await newAssistant.first().click();
    await page.getByLabel("Assistant name").fill(ASSISTANT_NAME);
    await page.getByRole("button", { name: "Create assistant" }).click();
    await expect(page.getByRole("heading", { name: ASSISTANT_NAME })).toBeVisible({
      timeout: 30_000,
    });
    assistantId = new URL(page.url()).pathname.split("/").filter(Boolean).at(-1) ?? "";
    expect(assistantId, "assistant id from the editor URL").not.toBe("");
  });

  test("add knowledge, bind it to the assistant, and get a cited playground answer", async ({
    page,
  }) => {
    await requireJourney(page);
    test.skip(!assistantId, "Assistant step did not complete; journey state is missing.");

    await page.goto("/studio/knowledge");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { name: "Knowledge" })).toBeVisible();
    const newBase = page.getByRole("button", { name: "New knowledge base" });
    if (await newBase.isVisible().catch(() => false)) await newBase.click();
    await page.getByLabel("Name", { exact: true }).fill(KB_NAME);
    await page.getByRole("button", { name: "Create knowledge base" }).click();
    await expect(page.getByRole("heading", { name: `Documents in ${KB_NAME}` })).toBeVisible({
      timeout: 30_000,
    });

    await page.getByLabel("Upload a document").setInputFiles({
      name: "journey-facts.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(`Delivery information. ${FACT}\n`, "utf-8"),
    });
    // Processing + embedding run in the backend worker; poll with Refresh.
    await expect
      .poll(
        async () => {
          await page.getByRole("button", { name: "Refresh" }).click();
          return page.getByRole("cell", { name: "Ready", exact: true }).count();
        },
        { timeout: 120_000, message: "document must reach Ready (worker + embeddings mock)" },
      )
      .toBeGreaterThan(0);

    // Only active bases answer; new bases may start as draft.
    const status = page.getByLabel("Status", { exact: true });
    if ((await status.inputValue()) !== "active") await status.selectOption("active");

    await page.goto(`/studio/assistants/${assistantId}`);
    await waitForAppReady(page);
    await page.getByLabel(new RegExp(KB_NAME)).check();
    await page.getByLabel("Status", { exact: true }).selectOption("active");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible({
      timeout: 30_000,
    });

    const playground = page.getByRole("region", { name: "Playground" });
    await playground.getByLabel("Message").fill("Do you deliver on Sunday, and when?");
    await playground.getByRole("button", { name: "Send" }).click();
    // A grounded answer from the mocked model, with its citation — and never
    // the fallback notice dressed up as success.
    await expect(playground.getByText("Sources")).toBeVisible({ timeout: 60_000 });
    await expect(playground.getByText(/journey-facts/)).toBeVisible();
    await expect(playground.getByText(/fallback because the AI model/)).toHaveCount(0);
  });

  test("publish the widget, capture a lead through it, and reply from the inbox", async ({
    page,
  }) => {
    await requireJourney(page);
    test.skip(!assistantId, "Assistant step did not complete; journey state is missing.");

    await page.goto(`/studio/assistants/${assistantId}/install`);
    await waitForAppReady(page);
    await expect(
      page.getByRole("heading", { name: `Add ${ASSISTANT_NAME} to your website` }),
    ).toBeVisible();
    const createWidget = page.getByRole("button", { name: "Create chat widget" });
    if (await createWidget.isVisible().catch(() => false)) await createWidget.click();

    await page.getByLabel("Allowed websites").fill("localhost\n127.0.0.1");
    await page.getByRole("button", { name: "Save domains" }).click();
    await expect(page.getByText("Domains saved.")).toBeVisible({ timeout: 30_000 });

    const snippet = await page.locator("pre code").first().innerText();
    const publicKey = snippet.match(/data-widget-id="([^"]+)"/)?.[1] ?? "";
    expect(publicKey, "widget public key in the embed snippet").not.toBe("");

    const publish = page.getByRole("button", { name: "Publish widget" });
    if (await publish.isVisible().catch(() => false)) await publish.click();
    await expect(page.getByText("Live on your website")).toBeVisible({ timeout: 30_000 });

    // A real visitor conversation + lead through the public widget API,
    // exactly as the embedded loader calls it.
    const origin = new URL(page.url()).origin;
    const visitorId = `journey-visitor-${stamp}`;
    const chat = await page.request.post("/api/widget/chat", {
      headers: { Origin: origin },
      data: {
        public_key: publicKey,
        visitor_id: visitorId,
        message: "When do you deliver on Sunday?",
      },
    });
    expect(chat.ok(), `widget chat must answer (${chat.status()})`).toBeTruthy();
    const chatBody = (await chat.json()) as {
      answer: string;
      conversation_id: string;
      session_token?: string;
      generated: boolean;
    };
    expect(chatBody.generated, "widget answer must come from the (mocked) model").toBe(true);
    conversationId = chatBody.conversation_id;

    const lead = await page.request.post("/api/widget/lead", {
      headers: {
        Origin: origin,
        ...(chatBody.session_token ? { "X-Widget-Session": chatBody.session_token } : {}),
      },
      data: {
        public_key: publicKey,
        visitor_id: visitorId,
        name: LEAD_NAME,
        email: LEAD_EMAIL,
        message: "Please confirm Sunday delivery.",
      },
    });
    expect(lead.ok(), `widget lead must be captured (${lead.status()})`).toBeTruthy();

    await page.goto("/studio/leads");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { name: "Leads" })).toBeVisible();
    await expect(page.getByText(LEAD_EMAIL)).toBeVisible({ timeout: 30_000 });

    await page.goto(`/studio/inbox/${conversationId}`);
    await waitForAppReady(page);
    await expect(page.getByText("When do you deliver on Sunday?")).toBeVisible({
      timeout: 30_000,
    });
    await page.getByLabel("Reply as your team").fill("Yes — Sunday delivery is 9 to 1.");
    await page.getByRole("button", { name: "Send reply" }).click();
    await expect(page.getByText(/Reply added to the conversation/)).toBeVisible({
      timeout: 30_000,
    });
  });

  test.afterAll(async ({ browser }) => {
    // Best-effort cleanup of the assistant; the workspace/knowledge/lead stay
    // in the disposable CI database. Never mask a journey failure here.
    if (!ENABLED || !assistantId) return;
    const context = await browser.newContext({
      baseURL: process.env["E2E_BASE_URL"] ?? "http://localhost:5173",
    });
    try {
      const page = await context.newPage();
      await page.goto("/auth/sign-in");
      await waitForAppReady(page);
      await page.getByLabel("Email address").fill(EMAIL);
      await page.getByRole("button", { name: "Email me a code" }).click();
      await page.getByLabel("Sign-in code").fill(await readSignInCode(page));
      await page.getByRole("button", { name: "Sign in", exact: true }).click();
      await page.waitForURL(/\/studio/, { timeout: 30_000 });
      await page.request.delete(`/api/agents/${assistantId}`);
    } catch {
      // Cleanup is best-effort only.
    } finally {
      await context.close();
    }
  });
});
