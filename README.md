<div align="center">

<img src="public/favicon.svg" alt="OraOne logo" width="72" height="72" />

# OraOne

**A website AI chat assistant that answers from your own documents — and captures the lead when it can't.**

[![CI](https://github.com/varunjakkampudi-tech/OraOne/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/varunjakkampudi-tech/OraOne/actions/workflows/ci.yml)
[![License: all rights reserved](https://img.shields.io/badge/license-all%20rights%20reserved-4f46e5)](LICENSE)
[![React 19](https://img.shields.io/badge/React-19-4f46e5)](https://react.dev)
[![TanStack Start](https://img.shields.io/badge/TanStack-Start-4f46e5)](https://tanstack.com/start)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.12-4f46e5)](https://fastapi.tiangolo.com)
[![PostgreSQL + pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4f46e5)](https://github.com/pgvector/pgvector)

<img src="public/og-image.png" alt="OraOne — website AI chat and lead capture" width="720" />

</div>

OraOne is **Product 1: the OraOne AI Chat Platform**, and this repository is that product.
North star: the simplest way for any business — especially a small, non-technical
owner — to answer customers and capture leads in minutes, without help (see
[decisions](docs/DECISIONS.md)).
A business creates an assistant, teaches it from its own documents, tests it in a
playground, embeds it on its website with one script tag, and then reviews conversations
and leads in Studio. Answers are grounded in the uploaded documents with citations; when
the documents don't cover a question, the assistant says so and captures the enquiry for
the team instead of inventing an answer.

> **Honest status (latest review: internal 86 / overall 80, 21 December 2026):**
> these are review scores, not completion percentages. The internal score
> covers the code, wording, tests and repository in this checkout, with the
> owner-paused gates below (legal approval, provider activation and
> production deployment) excluded from it; the overall score also counts
> those paused gates. Neither score is a marketing claim, and neither is
> 100%. The code is built
> and tested, and a static preview is live at
> [oraone.in](https://oraone.in) (GitHub Pages), but there is no production backend
> server yet, so nothing here is live for customers today. Sign-up is **closed** until the
> legal documents are approved (the legal pages are drafts); access is by request via
> founder@oraone.in, the only confirmed mailbox. Billing is off in the code: OraOne
> is a **free beta** (`ORAONE_FREE_ACCESS_ONLY=true` by default), there is no paid
> checkout, and no paid pricing has been announced — pricing copy says free beta /
> request access only. Free-plan AI use is capped (100 AI messages/day, 250,000
> tokens/month, and estimated-spend caps of US$1/day and US$5/month per
> organization, tunable via `AI_DAILY_USD_CAP` / `AI_MONTHLY_USD_CAP`); see
> [decisions](docs/DECISIONS.md). Cloudflare Turnstile CAPTCHA is optional and
> only active when its keys are configured; without them the existing rate
> limits and email-code sign-in apply. WhatsApp, voice calls and
> Telugu-language chat are **roadmap**, not live features. The sample workspace
> (`/app`) uses example data only and is labelled as a demo.
>
> **Design:** Theme v3 (white/ink/indigo) — Inter everywhere, owner-selected
> 18 December 2026 — is applied across the
> marketing site and Studio; it supersedes the earlier Ink & Amber theme. Tokens live
> in `src/styles.css` and `src/styles/design-system.css`.
>
> **Paused gates to 100%** (outside the code, paused by the owner until all
> projects are complete — not current blockers): a provisioned production
> server and DNS; live sign-in mail sending proof and an OpenRouter key with
> production limits; provider accounts, business verification and live
> testing for WhatsApp, Instagram and voice (Twilio/ElevenLabs);
> owner-approved legal text to open sign-up; backup/restore and deployment
> drills on the real host; and Telugu-language setup and testing with real
> business documents. Sign-up stays closed and those channels stay labelled
> roadmap until each gate is actually done.
> See the [product portfolio](docs/PRODUCT-PORTFOLIO.md) for the full gate list.

## What is built vs. what is roadmap

Status labels are defined in the [product portfolio](docs/PRODUCT-PORTFOLIO.md):
**Built** = code and automated tests exist here; **Live-needs-account** = built, but a
provider account, mail service or setup step is still required before customers can use
it; **Planned** = not built in this repository. Built is never a claim of being live.

| Area                                                               | Status                                                                                                                                                                                                                                           |
| ------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Website chat widget (script tag, browser SDK, React, REST)         | Built — see the [website guide](docs/guides/WEBSITE-WIDGET.md)                                                                                                                                                                                   |
| Assistants, playground, knowledge documents + cited search         | Built. Live-needs-account: AI replies need an OpenRouter key                                                                                                                                                                                     |
| Conversations inbox, leads and lead import                         | Built                                                                                                                                                                                                                                            |
| Passwordless sign-in (email codes, Resend primary / SMTP fallback) | Built. Live-needs-account: production needs the mail service configured                                                                                                                                                                          |
| Workspaces, organizations, team and invites, RBAC                  | Built                                                                                                                                                                                                                                            |
| Usage, analytics, API keys, outbound webhooks                      | Built                                                                                                                                                                                                                                            |
| Billing                                                            | Built but **off** (free beta, `ORAONE_FREE_ACCESS_ONLY=true` default). No paid checkout, no prices published; AI caps in [decisions](docs/DECISIONS.md)                                                                                          |
| Public marketing site, documentation and legal pages               | Built (truthful wedge copy; legal pages are drafts for review)                                                                                                                                                                                   |
| Platform admin console (staff)                                     | Built: verified platform-role access, live overview/users/organizations/audit/usage panels, configuration console. Support inbox lists public contact/demo/sales submissions; AI-provider and settings panels point to the configuration console |
| WhatsApp, voice calls, Instagram, omnichannel inbox                | Code exists; **roadmap for customers** — needs provider accounts, business verification and live testing                                                                                                                                         |
| Telugu-language chat                                               | **Roadmap** — needs setup and testing with real business documents                                                                                                                                                                               |
| Workflows, marketing campaigns, marketplace, integrations          | Built (partial) — see blockers in the [portfolio](docs/PRODUCT-PORTFOLIO.md)                                                                                                                                                                     |
| Mobile applications                                                | Planned — not in this repository                                                                                                                                                                                                                 |
| OraOne OS                                                          | Long-term vision, not a product yet                                                                                                                                                                                                              |

## Architecture

| Path                      | What it is                                                                                                                                                            |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/`                    | Web application (TanStack Start + React 19), server-rendered by Nitro. Theme v3 design system (white / ink / indigo, Inter); logo in `src/components/oraone/logo.tsx` |
| `backend/`                | FastAPI API, PostgreSQL models, Alembic migrations, background worker, tests                                                                                          |
| `public/widget.js`        | Embeddable website chat loader (Shadow DOM, no secrets)                                                                                                               |
| `e2e/`                    | Playwright end-to-end suites                                                                                                                                          |
| `docs/`                   | Architecture, guides and operations documentation                                                                                                                     |
| `docker-compose.dev.yml`  | Local PostgreSQL (pgvector) and Redis                                                                                                                                 |
| `docker-compose.prod.yml` | Production stack behind Caddy (not currently deployed)                                                                                                                |

The browser talks to one origin: the web app and `/api` share it, sessions are httpOnly
cookies, and no token is stored in the browser. Every AI model call goes through
[OpenRouter](https://openrouter.ai); no other AI provider is used.

```mermaid
flowchart LR
  Browser["Browser or embedded widget"] --> Edge["Caddy (production edge)"]
  Edge -->|Web and widget.js| Web["TanStack Start / Nitro"]
  Edge -->|/api/*| API["FastAPI"]
  API --> DB[("PostgreSQL + pgvector")]
  API --> Cache[("Redis")]
  Worker["Background worker"] --> DB
  Worker --> Cache
  API --> Uploads[("Shared upload volume")]
  Worker --> Uploads
  API --> Provider["OpenRouter"]
  Worker --> Provider
  API --> Mail["Resend / SMTP<br/>(sign-in codes)"]
```

### Sign-in (passwordless email code)

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant W as Web app
  participant A as API
  participant M as Resend / SMTP
  U->>W: Enter email
  W->>A: POST /api/auth/email-code/request
  A->>M: Send six-digit code (5 min, single use)
  A-->>W: 200 for known and unknown emails alike
  U->>W: Enter code
  W->>A: POST /api/auth/email-code/verify
  A-->>W: Set httpOnly access and refresh cookies
  W->>A: GET /api/auth/identity
  A-->>W: User, organization and workspace
  W-->>U: Open Studio
```

### Assistant reply and widget lifecycle

```mermaid
flowchart TD
  Install["Owner creates assistant + widget in Studio,<br/>pastes script tag on their site"] --> Load["widget.js loads config,<br/>opens a visitor session"]
  Load --> Ask["Visitor asks a question"]
  Ask --> Check{"Widget published,<br/>domain allowed,<br/>within rate limit?"}
  Check -- no --> Silent["Nothing is shown / request refused"]
  Check -- yes --> Search["Search knowledge documents<br/>(pgvector)"]
  Search --> Found{"Relevant sources found?"}
  Found -- yes --> Answer["OpenRouter answer grounded<br/>in sources, with citations"]
  Found -- no --> Honest["Say it isn't covered;<br/>offer to capture the enquiry"]
  Answer --> Save["Save conversation, usage, audit event"]
  Honest --> Lead["Capture lead details for the team"]
  Lead --> Save
  Save --> Inbox["Team reviews in Studio inbox / leads"]
```

More diagrams (model routing, widget runtime, deployment, RBAC) are in
[docs/architecture/DIAGRAMS.md](docs/architecture/DIAGRAMS.md).

## Quick start

Prerequisites: Bun 1.4+, Node.js 22+, Python 3.11+ (3.12 in CI), Docker.
Full guide: [docs/guides/QUICKSTART.md](docs/guides/QUICKSTART.md).

| Service                            | Local address           |
| ---------------------------------- | ----------------------- |
| Web app (Vite dev server)          | <http://localhost:5173> |
| API (FastAPI / uvicorn)            | <http://localhost:8000> |
| PostgreSQL (pgvector, via Compose) | `localhost:5433`        |
| Redis (via Compose)                | `localhost:6379`        |

**1. Database and cache** (all platforms):

```bash
docker compose -f docker-compose.dev.yml up -d postgres redis
```

**2. API** — Linux / macOS:

```bash
cd backend
cp .env.example .env   # set JWT_SECRET_KEY and ALLOW_DEV_PASSWORD_LOGIN=true
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/seed_dev_users.py
.venv/bin/python -m uvicorn server:app --reload --port 8000
```

**2. API** — Windows (PowerShell):

```powershell
cd backend
Copy-Item .env.example .env   # set JWT_SECRET_KEY and ALLOW_DEV_PASSWORD_LOGIN=true
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python scripts\seed_dev_users.py
.venv\Scripts\python -m uvicorn server:app --reload --port 8000
```

**3. Web app** (second terminal, repository root, all platforms):

```bash
bun install
bun run dev   # http://localhost:5173 — /api is proxied to port 8000
```

Set `OPENROUTER_API_KEY` in `backend/.env` to enable assistant replies. Every variable
is documented in one place: [docs/operations/CONFIGURATION.md](docs/operations/CONFIGURATION.md).

### Local accounts

The seed script creates two generic local accounts: `dev@oraone.in` (user) and
`admin@oraone.in` (platform owner). No password for them is stored in this repository.
Set `SEED_DEV_PASSWORD` and `SEED_ADMIN_PASSWORD` in `backend/.env` before seeding, or
let the script generate random passwords and print them once — save those in a password
manager, because re-running the script resets them. Use the **Developer sign-in** panel
on the sign-in page (development builds only). The seed script refuses to run unless
`ENVIRONMENT` is explicitly `development`. Never seed these accounts on a server.

## Commands

| Task                    | Command                                                           |
| ----------------------- | ----------------------------------------------------------------- |
| Type check              | `bun run typecheck`                                               |
| Lint                    | `bun run lint` (fix: `bun run lint:fix`)                          |
| Format check            | `bun run format:check` (fix: `bun run format`)                    |
| Unit tests              | `bun run test`                                                    |
| Production build        | `bun run build`                                                   |
| Backend tests           | `cd backend && python -m pytest -q`                               |
| Backend format and lint | `cd backend && ruff format . && ruff check .`                     |
| End-to-end (browser)    | `bun run test:e2e` (default mocked-API suites; see testing guide) |
| Full local verification | `bun run verify`                                                  |

See [docs/guides/TESTING.md](docs/guides/TESTING.md) for prerequisites and suites.

## Continuous integration and deployment

| Workflow             | Purpose                                                                                                                                                                                                                                                                            |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ci.yml`             | On pull requests and pushes to `main` and `develop`: web and backend checks (including format check), Playwright at 390 and 1280 px, production image build and boot checks, secret scan (gitleaks, fails on findings) and dependency audits (bun audit high/critical, pip-audit). |
| `deploy.yml`         | Manual only (`workflow_dispatch`), only from `main`, through the `production` environment.                                                                                                                                                                                         |
| `fix-formatting.yml` | Manual. Formats the code and opens a pull request.                                                                                                                                                                                                                                 |
| `pages-preview.yml`  | On pushes to `develop`: builds the static frontend preview and deploys it to GitHub Pages (oraone.in). Preview only — no backend, no customer data.                                                                                                                                |

Nothing deploys to production on a push or a pull request; pushes to `develop` deploy only the static Pages preview, and image build/boot checks on a CI runner
do not prove production readiness. **There is no production server yet**: the Compose
production stack, Caddy edge and deploy workflow are ready in the repository, but no host
is currently provisioned or serving traffic. When a server is provisioned, follow
[docs/operations/DEPLOYMENT.md](docs/operations/DEPLOYMENT.md) and
[docs/HOSTINGER-DEPLOYMENT.md](docs/HOSTINGER-DEPLOYMENT.md), then complete the
[release checklist](docs/operations/RELEASE-CHECKLIST.md) before claiming anything is live.

Development happens on the `develop` branch; `main` is updated only when a release is ready.

## Documentation

Start at the [documentation map](docs/README.md). The essentials:

- [Decisions record (free beta, AI caps, licence, Turnstile)](docs/DECISIONS.md) · [Product portfolio: status and blockers](docs/PRODUCT-PORTFOLIO.md) · [Roadmap](docs/ROADMAP.md) · [Vision and mission (draft)](docs/VISION-AND-MISSION.md)
- [Quickstart](docs/guides/QUICKSTART.md) · [Add OraOne to your website](docs/guides/WEBSITE-WIDGET.md) · [Products guide](docs/guides/PRODUCTS.md)
- [Configuration reference (every environment variable)](docs/operations/CONFIGURATION.md) · [Admin and configuration guide](docs/guides/ADMIN-CONFIG.md)
- [Architecture and flow diagrams](docs/architecture/DIAGRAMS.md) · [Authentication and RBAC](docs/architecture/AUTHENTICATION-RBAC.md) · [Design system](docs/design/README.md)
- [Testing](docs/guides/TESTING.md) · [Deployment](docs/operations/DEPLOYMENT.md) · [Backup and restore](docs/operations/BACKUP-RESTORE.md) · [Runbook](docs/operations/RUNBOOK.md)
- [Security model](docs/security/SECURITY-MODEL.md) · [Security controls and accepted risks](docs/operations/SECURITY.md) · [Report a vulnerability](SECURITY.md)
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Support](SUPPORT.md)

## Contact

Questions about the product, beta access or licensing: **founder@oraone.in**.

## Licence

See [LICENSE](LICENSE). This repository is publicly visible for viewing and evaluation
only; all rights are reserved by OraOne and public access grants
no license to use, copy, modify or distribute the code.
