# End-to-end tests for the product surfaces

These tests open the web app in a real browser and check that each page a visitor or a signed-in user can reach shows its main content, does not scroll sideways, and throws no uncaught JavaScript errors. The configured widths are 390 px (phone), 768 px (tablet) and 1280 px (desktop), and the CI browser job runs all three projects.

## How to run

From the repository root:

```sh
bun run test:e2e
```

- If the web app is already running on http://localhost:5173, the tests use it.
- If nothing is running there, Playwright starts the dev server (`npm run dev`, per `playwright.config.ts`) for the run and stops it afterwards.
- To test another address, set `E2E_BASE_URL`, for example `E2E_BASE_URL=http://localhost:5173 bun run test:e2e`.
- The browser is the Chromium build that is already installed on this machine (Playwright's `chromium-1248`). If it is missing on another machine, run `npx playwright install chromium` once. The tests do not download browsers on their own.
- No backend is needed for the default run. The Studio and install pages get their data from a mock inside the browser.

Results print one line per test and project (`390`, `768`, `1280`). A failing run saves a screenshot and a trace under `test-results/`.

## What each file proves

Files are listed in the order they run. Each one runs at all three widths.

| File                          | What it proves                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `public-site.spec.ts`         | The homepage, products, pricing, docs, contact, privacy, terms and cookie pages load, show a main heading, do not scroll sideways, and throw no uncaught errors.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `studio.spec.ts`              | The OraOne OS hub at `/studio` shows its heading and one card per product area, and the four navigation groups are present. Channel cards read "Not connected yet" with no assistant, and "Connected" for website chat when the mock reports an active chat channel. The four channel setup pages (`/studio/channels/<name>`) show their checklist, and an unknown name shows a plain message. Assistants (`/studio/assistants`), Inbox, Leads, Team, Billing, Calls and Workflows show their main heading with the mocked account. The Inbox channel filter appears when there is at least one conversation. The Calls page shows its "No call campaigns yet." empty state. |
| `admin.spec.ts`               | `/admin?preview=design` shows the design-preview notice (not signed in, no admin permissions, sample data only). The Users page reports its live panel is disabled in design preview instead of listing real users.                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `install.spec.ts`             | The assistant install page shows the "Copy code" control and the "Waiting for first visit" state, because the mock reports that no visitor has loaded the widget yet.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `auth.spec.ts`                | The sign-in page shows the email-code form and the form has no password field. Nothing is submitted.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `channel-setup.spec.ts`       | WhatsApp channel setup at phone width against the mocked API: checklist, binding form and the exact PATCH body it sends. No provider is reached.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `route-health.spec.ts`        | Every page file in `src/routes` loads a real screen (390 px and 1280 px; 768 px skipped) against the mocked API, with no error boundary, sideways scroll or uncaught errors.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `key-routes.spec.ts`          | Key Studio and public routes render their main content at each width against the mocked API.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `visual.spec.ts`              | Screenshot comparisons for key layouts at 390, 768 and 1280 px; baselines live in `e2e/visual.spec.ts-snapshots/` and are recaptured on Linux with `--update-snapshots`, reviewing every changed image.                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `visual-admin-states.spec.ts` | Screenshot comparisons for the admin console and system states at 1440, 1280, 768 and 390 px; baselines live beside the spec.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `accessibility.spec.ts`       | Axe checks against WCAG 2.1 AA; serious and critical findings fail.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `seo.spec.ts`                 | Every sitemap page is a complete, indexable document: unique title, description, self-canonical, exactly one `h1`, and a language.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `links.spec.ts`               | Every internal link on the main screens leads to a real page, not a 404.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `responsive.spec.ts`          | Layout holds at 360, 390, 768 and 1280 px widths.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `controls.spec.ts`            | Every visible button on a screen is clicked (data-changing and session-ending controls skipped by name) with no uncaught JavaScript errors.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |

Shared code:

- `product-support.ts` holds the API mock, the horizontal-scroll check, the page-error collector and the hydration wait.
- `fixtures.ts` aborts any Google Fonts request as a guard: fonts are self-hosted (`public/fonts/`), so a request to a font host would be a regression and must not change results.

## What is mocked

Studio and install tests answer every `/api` request inside the browser with fixed fake data. Requests whose path does not start with `/api/` are passed through untouched, so the app's own modules still load.

- The account is `mock.user@example.test`, the organization is "Mock Organization", and the workspace is "Mock workspace".
- Lists are empty, except for the widget on the install page and one fake conversation in the Inbox filter test.
- The hub's "Connected" test answers `/api/agents` and `/api/agents/<id>/channels` with one assistant and an active website chat channel. Without an assistant, every channel card reads "Not connected yet".
- Billing shows a free "Starter" plan with no charges.
- The mock accepts only `GET`. Any write returns 405, so the tests cannot change data.
- Unknown `/api` paths return 404, so a missing mock shows up as an error on the page.

The auth and admin tests do not call the API. The public pages are not mocked; they are served by the dev server.

## What is not tested here, and what needs a real account

These checks need a real environment and are not covered by this suite:

- **Real sign-in.** The email-code flow, email delivery and session cookies are not exercised. The suite never requests a code.
- **Real workspace data.** Assistants, conversations, leads, calls, team members and billing are shown from fixtures only. Real data needs a signed-in test account on a running backend.
- **Verified website install.** The install page is only checked in its waiting state. Confirming a visit needs the widget embedded on a real site.
- **Staff admin.** The default suite only opens the labelled design preview (`/admin?preview=design`, sample data, no permissions). The verified platform-admin panels need a real super-admin account on a running backend and are not exercised here.
- **Development-only password panel.** The sign-in page in development builds also shows a password form for seeded developer accounts. It is intentionally outside the checked form and does not exist in production builds.
- **Other pages.** Only the routes listed above are covered. Onboarding, the older `/app` workspace and the remaining Studio pages are not in this suite.

## Older suites in this folder

The other `*.spec.ts` files in this folder (`critical.spec.ts`, `multi-user.spec.ts`, `regression.spec.ts`, `sanity.spec.ts`, `smoke.spec.ts`, `widget.spec.ts`, and the separately configured `journey.spec.ts` below) were written for a live backend, a different port and several browsers. They are not part of `bun run test:e2e`, which runs only the fifteen files in `playwright.config.ts` `testMatch`. They are kept as they were and can be run separately once their backend and accounts are set up.

## Real-backend journey (`journey.spec.ts`)

`journey.spec.ts` walks the whole product against a real backend: sign-up
legal gate, email-code sign-in, workspace and assistant creation, knowledge
upload and binding, a cited playground answer, widget publish, lead capture
through the public widget API, and an inbox reply. It is deliberately not in
the default `testMatch`, because it needs the full stack: Postgres
(pgvector) + Redis, a migrated dev backend, the seeded journey account
(`backend/scripts/seed_e2e_journey.py`), Mailpit capturing the sign-in code
over plain SMTP (`E2E_OTP_MAILBOX_URL` is its HTTP base URL), and the
OpenRouter stub in `e2e/support/openrouter-stub.mjs` serving chat and
embeddings via `OPENROUTER_BASE_URL` with a fake key. The spec header lists
the exact contract for each, and `docs/operations/CI-JOURNEY-PACK.md` holds
the ready-to-paste CI job plus the same stack run locally. Without
`E2E_REAL_BACKEND=1` and those services every journey test skips with the
reason; a skip is not a pass. The stub has its own contract tests:
`node --test e2e/support/openrouter-stub.test.mjs`. The seeded-admin half
(`admin-journey.spec.ts`) already runs in the same CI job; locally use
`scripts/run-admin-journey-local.sh` (`--check` verifies the setup
without running tests or printing secrets).
