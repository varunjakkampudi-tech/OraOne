# Testing

OraOne has four layers of automated tests. CI (`.github/workflows/ci.yml`) runs the web lint,
typecheck and unit tests, the backend lint and tests, and the Playwright browser tests at 390 and
1280 px. It runs on pull requests and on pushes to `main`. The 768 px browser project is not run
in CI.

| Layer                        | Tool                   | Command                                                | Covers                                          |
| ---------------------------- | ---------------------- | ------------------------------------------------------ | ----------------------------------------------- |
| Web unit                     | Vitest                 | `bun run test`                                         | API client, mapping rules, UI helpers           |
| Backend unit and integration | pytest                 | `cd backend && python -m pytest -q`                    | Auth, tenancy, RAG, billing, workers, endpoints |
| End-to-end                   | Playwright             | `bun run test:e2e`                                     | The running application in real browsers        |
| Formatting and lint          | Prettier, ESLint, Ruff | `bun run format:check`, `bun run lint`, `ruff check .` | Code quality                                    |

## End-to-end suites

`bun run test:e2e` runs the default browser suites: the spec files named in
`testMatch` in `playwright.config.ts` (`public-site`, `studio`,
`channel-setup`, `admin`, `install`, `auth` and `route-health`) at 390, 768
and 1280 px. Studio, admin and install tests mock every `/api` request in
the browser, so **no backend, PostgreSQL or Redis is needed** — Playwright
starts the Vite dev server itself (or reuses one already on
`E2E_BASE_URL`, default `http://localhost:5173`). CI runs the 390 and 1280
projects.

```bash
bun run test:e2e                                   # default suites, all widths
bunx playwright test --project=390                 # one width
bunx playwright test e2e/admin.spec.ts             # one file
bunx playwright test --config e2e/journey.config.ts  # real-backend journey (below)
```

The first run installs the browser:

```bash
bunx playwright install --with-deps chromium
```

### Real-backend journey

`e2e/journey.spec.ts` (via `e2e/journey.config.ts`) is the one suite that
needs the full local stack: PostgreSQL and Redis
(`docker compose -f docker-compose.dev.yml up -d postgres redis`), migrated
and seeded (`cd backend && alembic upgrade head && python
scripts/seed_dev_users.py`), the API running with
`ALLOW_DEV_PASSWORD_LOGIN=true` in `backend/.env`, and
`E2E_REAL_BACKEND=1`. Its header documents the exact CI services it needs.

### Legacy tagged suites (not in the default run)

Older spec files in `e2e/` (`smoke`, `sanity`, `critical`, `regression`,
`visual`, `accessibility`, `responsive`, `seo`, `links`, `controls`,
`widget`, `multi-user`, `auth` helpers and others) carry `@smoke` /
`@sanity` / `@critical` / `@regression` / `@visual` title tags, but they
are **not** in `testMatch`, so the default run does not execute them and
there are no `test:e2e:<tag>` scripts — earlier versions of this guide
claimed otherwise, which was wrong. They were written against a live API
stack; re-wiring any of them means adding the file to `testMatch` (or a
separate config like the journey's), running it against the current UI, and
fixing stale assertions first. `e2e/seo.spec.ts` additionally reads
`public/sitemap.xml`, which `scripts/generate-sitemap.ts` writes before
every build.

### Browsers and devices

Projects in `playwright.config.ts`: Chromium at 390, 768 and 1280 px. CI runs the 390 and 1280
projects. Firefox, WebKit and mobile device emulation are not configured.

### Visual baselines

The legacy visual suite is not in the default run (see above) and its old
pre-theme baselines were deleted in December 2026. If it is re-wired,
generate fresh baselines with `--update-snapshots`, review every image, and
commit them with the config change.

### Reports

Failing runs keep a trace and a screenshot in `test-results/`. The config uses the list reporter,
so no HTML report is written by default. When the browser job fails, CI uploads `test-results/`
and `playwright-report/` as an artifact.

## Backend tests

`backend/tests/` uses a real PostgreSQL database for database-backed tests, and
skips them cleanly when none is reachable. CI runs them against a pgvector service.

## Formatting

- Web: `bun run format` (Prettier) and `bun run lint:fix` (ESLint).
- Backend: `cd backend && ruff format . && ruff check . --fix`.

The **Fix formatting** workflow applies the same commands in CI and opens a pull request.
