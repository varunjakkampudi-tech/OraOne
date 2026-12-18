## App architecture

- Keep product availability in a central registry so navigation and page states agree.
- Use shared page-family views with individual TanStack file routes and leaf metadata so every destination supports direct navigation.
- Keep the current experience explicitly demonstrational until identity and service connections are configured; never simulate backend success.
- Mount the workspace shell in the root route around workspace outlets so workspace selection survives client navigation.
- Keep workspace context values referentially stable and preload links on intent so shell controls do not redraw page consumers and destinations warm before navigation.
- Load the isolated dashboard chart lazily and debounce resize measurement so chart dependencies do not block unrelated screens or redraw on every sidebar animation frame.
- Keep marketing, authentication, onboarding and administration in separate page-family modules; the public root and workspace /app stay distinct so dashboard behavior is preserved.
- Use router pending boundaries and Suspense fallbacks for real loading; never introduce artificial service delays or optimistic success for disconnected services.
- Keep preview service capabilities explicit in a shared registry; identity and privileged operations remain unavailable until the authoritative services verify them.
- Load shared readability refinements after the legacy theme stylesheet so all page families retain consistent typography without duplicating page implementations.
- Generate per-leaf canonical and indexing metadata from the route inventory; exclude private previews and unapproved policies from the public sitemap.
- Keep app-tour media opt-in with native video controls and no preload so marketing media does not slow initial navigation.
- Use dialog primitives for mobile navigation so focus, Escape dismissal and scroll locking are shared across all page families.

- Keep recovery aliases as router redirects to one canonical destination so duplicate account screens cannot diverge.
- Derive sidebar selection with exact home matching and explicit route metadata so router prefix matches cannot select two destinations.
- Real signed-in features live under src/routes/_authenticated/ (/studio); /app stays the sample workspace — keeps the demo intact while live data is RLS-scoped by workspace membership.
- Auth is passwordless email code only; password recovery routes redirect to sign-in — there is no password to reset.
- Share one dropdown selection per shell and derive sample details from visible records so menus and filtered details cannot diverge.

## Repository rules

- Work only on the `develop` branch. Do not create feature or other branches unless the owner explicitly changes this rule. Sync/promote to `main` only when the work is ready for release; deploys run only from `main`, manually.
- Never mention the owner's name anywhere in the app, website, UI copy, placeholders, examples, documentation or credits. Use generic wording ("owner", "developer", "Your full name"). Unavoidable technical identifiers (for example the GitHub username in URLs or CODEOWNERS) are the only exception.
- This repository is public with a proprietary, all-rights-reserved LICENSE (see LICENSE). Treat everything committed as public: no secrets, passwords, API keys, tokens, private keys, real environment values, server IPs or SSH details in code, docs, examples or commit messages. Use placeholders in templates (`.env.example`, `.env.production.example`) and keep real values only in git-ignored env files or the host's secret store.
- Development seed accounts have no committed passwords: `backend/scripts/seed_dev_users.py` reads `SEED_DEV_PASSWORD` / `SEED_ADMIN_PASSWORD` or generates random passwords printed once, and refuses to run unless `ENVIRONMENT` is explicitly `development`. Never seed development accounts on a server, and never reintroduce well-known credentials.
- Production deploys are manual only (`deploy.yml`, from `main`, through the `production` environment). Never add a deploy trigger on push or pull request, and never print environment values or `docker compose config` output (without `--quiet`) in logs, tickets or chat.

## Design system (Theme v3 — white / ink / indigo)

- Theme v3 is canonical (selected 2026-12-18, Stripe-like): white ground (`#fff` / `#FAFAFC`), near-black ink text (`--ink`, `#0A0E1A`), indigo (`--brand` / `--primary`, `#4F46E5`) as the single brand/action colour, hairline borders (`#E6E8EF`), subtle shadow only on product panels/cards, 8–12px radius. No amber, no dark hero, no gradients/glow/glass. Tokens live in `src/styles.css` and `src/styles/design-system.css` — use the tokens, never hard-code a competing palette in components or docs. Legacy token names (`--amber`, `--cyan`, `--surface-dark`, …) are kept only so existing markup re-skins; their values are indigo/slate/light.
- Header and footer are white with hairline borders; product panels are white with a soft shadow and dense, realistic UI; green is reserved for live/success dots, red for destructive. Focus ring is visible indigo; keep contrast AA.
- Typography is self-hosted Inter everywhere (display headings are Inter with tight tracking, `-0.02em` to `-0.04em`) from `public/fonts/`; do not add webfont CDN links. Keep the font licence file with the fonts.
- The logo is the SVG component `src/components/oraone/logo.tsx` (indigo tile, white "O" ring and dot); `public/favicon.svg`, `public/favicon.png` and `public/og-image.png` derive from it. Do not generate or commit replacement logo artwork.
- Truthful wedge in every surface (site, Studio, docs, README): website AI chat + lead capture is the product today; WhatsApp, voice calls and Telugu are roadmap until provider setup and live testing are done. Billing is off — no invented prices, customers, testimonials, uptime or availability claims. Sample/demo data must be labelled as such.
- No studio screenshots in public pages or docs unless captured from a generic sample workspace and checked for real names/emails/phones (Phase 2 deleted the old captures for exactly this reason; see `docs/operations/MEDIA-REVIEW.md`).
- Keep status language consistent with `docs/PRODUCT-PORTFOLIO.md` (Built / Live-needs-account / Planned) and record user-visible changes in `CHANGELOG.md` under Unreleased.
