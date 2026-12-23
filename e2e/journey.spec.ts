import type { BrowserContext, Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { waitForAppReady } from "./helpers";

/**
 * Real-backend journey: sign-up gate -> email-code sign-in -> workspace ->
 * assistant -> knowledge -> playground (with citations) -> widget -> lead ->
 * inbox reply. Nothing here is mocked in the browser; every step talks to a
 * real OraOne backend through the web origin's /api proxy.
 *
 * This spec is NOT part of the default `npm run test:e2e` run (it is absent
 * from playwright.config.ts testMatch). Run it explicitly:
 *
 *   E2E_REAL_BACKEND=1 \
 *   E2E_JOURNEY_EMAIL=journey@example.com \
 *   E2E_OTP_MAILBOX_URL=http://127.0.0.1:8025 \
 *     bunx playwright test --config e2e/journey.config.ts --project=1280
 *
 * Services it needs (the CI job that provides them is ready to paste into
 * ci.yml from docs/operations/CI-JOURNEY-PACK.md):
 *   1. Postgres (pgvector) + Redis, migrated (`alembic upgrade head`).
 *   2. The backend in ENVIRONMENT=development on the /api proxy target
 *      (API_PROXY_TARGET, default http://localhost:8000). Document
 *      processing runs as a background task in the API process, so no
 *      separate worker is required for this journey.
 *   3. The seeded existing account for E2E_JOURNEY_EMAIL
 *      (`backend/scripts/seed_e2e_journey.py`; sign-up may be closed by the
 *      legal gate, so the journey signs in, never registers).
 *   4. Mailpit for mail: the backend's SMTP fallback points at it
 *      (SMTP_HOST/SMTP_PORT, SMTP_USE_SSL=false, SMTP_USE_STARTTLS=false,
 *      no RESEND_API_KEY), and E2E_OTP_MAILBOX_URL is Mailpit's HTTP base
 *      URL. The code is read from the message subject
 *      ("123456 is your OraOne sign-in code") via Mailpit's /api/v1 API.
 *   5. The OpenRouter stub (e2e/support/openrouter-stub.mjs):
 *      OPENROUTER_BASE_URL=http://127.0.0.1:4010/v1 with any fake
 *      OPENROUTER_API_KEY. It serves chat completions and embeddings,
 *      answering verbatim from the retrieved context, so the playground
 *      step can assert a real answer plus Sources and fail on the fallback
 *      notice. No real AI key is used.
 *   6. The web dev server (Playwright starts it, or E2E_BASE_URL).
 *
 * The steps share one browser context on purpose: they are one signed-in
 * session (Playwright's per-test contexts would sign the later steps out),
 * and a second sign-in would also hit the 60-second code resend cooldown.
 *
 * When the env or the backend is unavailable every test skips with the
 * reason — a skip here never means the journey passed.
 */

const ENABLED = process.env["E2E_REAL_BACKEND"] === "1";
const EMAIL = process.env["E2E_JOURNEY_EMAIL"] ?? "";
const MAILBOX_URL = (process.env["E2E_OTP_MAILBOX_URL"] ?? "").replace(/\/$/, "");
const BASE_URL = process.env["E2E_BASE_URL"] ?? "http://localhost:5173";
const SKIP_REASON =
  "Real-backend journey needs E2E_REAL_BACKEND=1, E2E_JOURNEY_EMAIL (seeded account) " +
  "and E2E_OTP_MAILBOX_URL (Mailpit base URL), plus a seeded dev backend with the " +
  "OpenRouter stub and Mailpit SMTP. See the header of e2e/journey.spec.ts and " +
  "docs/operations/CI-JOURNEY-PACK.md.";

const stamp = Date.now();
const WORKSPACE_NAME = `Journey workspace ${stamp}`;
const ASSISTANT_NAME = `Journey assistant ${stamp}`;
const KB_NAME = `Journey knowledge ${stamp}`;
const LEAD_NAME = `Journey Visitor ${stamp}`;
const LEAD_EMAIL = `journey-visitor-${stamp}@example.com`;
const FACT = "Sunday delivery runs from 9 in the morning to 1 in the afternoon.";

let context: BrowserContext | undefined;
let page: Page | undefined;
let assistantId = "";
let conversationId = "";

async function requireJourney(): Promise<Page> {
  test.skip(!ENABLED || !EMAIL || !MAILBOX_URL, SKIP_REASON);
  if (!page) throw new Error("Journey page was not created in beforeAll.");
  const ready = await page.request
    .get("/api/health/ready", { timeout: 5_000 })
    .then((health) => health.ok())
    .catch(() => false);
  test.skip(!ready, `Backend is not reachable/ready via /api/health/ready. ${SKIP_REASON}`);
  return page;
}

interface MailpitMessage {
  ID: string;
  Subject?: string;
  Created?: string;
  To?: Array<{ Address?: string }>;
}

/** Empty the capture mailbox so a stale code can never be read back. */
async function clearMailbox(p: Page): Promise<void> {
  await p.request.delete(`${MAILBOX_URL}/api/v1/messages`).catch(() => null);
}

async function readSignInCode(p: Page): Promise<string> {
  // Poll Mailpit; the code email may land a moment after the request. The
  // subject carries the code, so no HTML parsing (and no false match on a
  // hex colour in the template) is involved.
  let code = "";
  await expect
    .poll(
      async () => {
        const response = await p.request
          .get(`${MAILBOX_URL}/api/v1/messages?limit=50`)
          .catch(() => null);
        if (!response?.ok()) return "";
        const body = (await response.json().catch(() => null)) as {
          messages?: MailpitMessage[];
        } | null;
        const mine = (body?.messages ?? [])
          .filter((message) =>
            (message.To ?? []).some(
              (to) => (to.Address ?? "").toLowerCase() === EMAIL.toLowerCase(),
            ),
          )
          .sort((a, b) => String(b.Created ?? "").localeCompare(String(a.Created ?? "")));
        code = mine[0]?.Subject?.match(/^(\d{6}) is your OraOne sign-in code/)?.[1] ?? "";
        return code;
      },
      { timeout: 30_000, message: "Mailpit must deliver the sign-in code" },
    )
    .toMatch(/^\d{6}$/);
  return code;
}

test.describe.serial("real-backend journey", () => {
  test.beforeAll(async ({ browser }) => {
    if (!ENABLED || !EMAIL || !MAILBOX_URL) return;
    context = await browser.newContext({ baseURL: BASE_URL });
    // Same font guard as the shared fixtures: fonts are self-hosted.
    await context.route(/https:\/\/fonts\.(googleapis|gstatic)\.com\//, (route) => route.abort());
    page = await context.newPage();
  });

  test("sign-up page matches the backend legal gate", async () => {
    const page = await requireJourney();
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

  test("sign-in with the emailed code opens the studio", async () => {
    const page = await requireJourney();
    await clearMailbox(page);
    await page.goto("/auth/sign-in");
    await waitForAppReady(page);
    await page.getByLabel("Email address").fill(EMAIL);
    await page.getByRole("button", { name: "Email me a code" }).click();
    await page.getByLabel("Sign-in code").fill(await readSignInCode(page));
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: /Good (morning|afternoon|evening)/ }),
    ).toBeVisible({
      timeout: 30_000,
    });
  });

  test("create a workspace and an assistant in it", async () => {
    const page = await requireJourney();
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

  test("add knowledge, bind it to the assistant, and get a cited playground answer", async () => {
    const page = await requireJourney();
    test.skip(!assistantId, "Assistant step did not complete; journey state is missing.");

    await page.goto("/studio/knowledge");
    await waitForAppReady(page);
    await expect(page.getByRole("heading", { name: "Your documents" })).toBeVisible();
    // With no folders yet the create form is already open; "New folder"
    // toggles it, so only click when the form is not showing.
    const nameInput = page.getByLabel("Name", { exact: true });
    if (!(await nameInput.isVisible().catch(() => false))) {
      await page.getByRole("button", { name: "New folder" }).click();
    }
    await nameInput.fill(KB_NAME);
    await page.getByRole("button", { name: "Create folder" }).click();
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
        { timeout: 120_000, message: "document must reach Ready (processing + embeddings stub)" },
      )
      .toBeGreaterThan(0);

    // Only active bases answer; new bases may start as draft.
    const status = page.getByLabel("Status", { exact: true });
    if ((await status.inputValue()) !== "active") await status.selectOption("active");

    await page.goto(`/studio/assistants/${assistantId}`);
    await waitForAppReady(page);
    await page.getByLabel(new RegExp(KB_NAME)).check();
    // Activation is refused without instructions (system prompt).
    await page
      .getByLabel("Instructions")
      .fill("Answer customer questions using the uploaded documents. Be brief and accurate.");
    await page.getByLabel("Status", { exact: true }).selectOption("active");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible({
      timeout: 30_000,
    });

    const playground = page.getByRole("region", { name: "Test your assistant" });
    await playground.getByLabel("Message").fill("Do you deliver on Sunday, and when?");
    await playground.getByRole("button", { name: "Send" }).click();
    // A grounded answer from the stubbed model, with its citation — and
    // never the fallback notice dressed up as success.
    await expect(playground.getByText(FACT)).toBeVisible({ timeout: 60_000 });
    await expect(playground.getByText("Sources")).toBeVisible();
    await expect(playground.getByText(/journey-facts/)).toBeVisible();
    await expect(playground.getByText(/fallback because the AI model/)).toHaveCount(0);
  });

  test("publish the widget, capture a lead through it, and reply from the inbox", async () => {
    const page = await requireJourney();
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
    expect(chatBody.generated, "widget answer must come from the (stubbed) model").toBe(true);
    expect(chatBody.answer, "widget answer must carry the uploaded fact").toContain(FACT);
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
    // The question is both the conversation title and the visitor message.
    await expect(page.getByRole("heading", { name: "When do you deliver on Sunday?" })).toBeVisible(
      { timeout: 30_000 },
    );
    await page.getByLabel("Reply as your team").fill("Yes — Sunday delivery is 9 to 1.");
    await page.getByRole("button", { name: "Send reply" }).click();
    await expect(page.getByText(/Reply added to the conversation/)).toBeVisible({
      timeout: 30_000,
    });
  });

  test.afterAll(async () => {
    // Best-effort cleanup of the assistant through the still-signed-in
    // session; the workspace/knowledge/lead stay in the disposable CI
    // database. Never mask a journey failure here.
    try {
      if (page && assistantId) await page.request.delete(`/api/agents/${assistantId}`);
    } catch {
      // Cleanup is best-effort only.
    } finally {
      await context?.close().catch(() => null);
    }
  });
});
