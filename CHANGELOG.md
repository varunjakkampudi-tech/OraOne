# Changelog

All notable changes to OraOne are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). OraOne has not had a
public release yet and is not deployed to a production server, so everything
below is under **Unreleased** until the first release is tagged.

## [Unreleased]

### Phase 3–5 — Product completeness, deployment artifacts, premium repo (December 2026)

- Citations persisted and shown in playground/inbox/widget; lead and contact
  owner notifications via Resend with honest no-op when mail is unconfigured.
- Worker sweeps for stuck documents/crawls/syncs; Meta webhook full-batch
  processing; search/pagination hardening; free-plan quotas enforced.
- Real-backend journey E2E spec (CI-gated), typed Studio API helpers.
- Deployment artifacts: unified `.env.production` contract, SHA-tagged images,
  Redis password/persistence, encrypted backup + restore-drill scripts,
  CI-gated deploy with pinned SSH host key (no server provisioned yet).
- Admin console wired to real platform-role verification with live panels,
  confirmed product/entitlement/flag writes, and a paginated users directory.
- Premium README, wording sweep, cleanup of unreferenced assets and 28 unused
  frontend dependencies.

### Phase 2 — Ink & Amber brand, truthful marketing, premium Studio (December 2026)

#### Added

- Ink & Amber design system: deep ink navy for text and primary actions, warm
  amber as the single brand accent, warm paper ground, self-hosted Inter and
  Sora variable fonts (`public/fonts/`, with licence file).
- SVG logo component (`src/components/oraone/logo.tsx`) — ink tile, paper "O"
  ring, amber notification dot — plus `public/favicon.svg` and
  `public/og-image.png` with Open Graph / JSON-LD metadata.
- Workspace switcher, team invite flow and a labelled sample-demo banner so
  example data is never mistaken for a real workspace.
- Signup consents and escalation-note drafts, ported and hardened from the
  development branch.

#### Changed

- Public marketing rewritten around the truthful wedge: **website AI chat +
  lead capture is the product today**; WhatsApp, voice calls and
  Telugu-language chat are labelled roadmap everywhere they appear.
- Pricing page states plainly that OraOne is free while in beta, billing is
  off and no payment details are collected; paid pricing will be announced in
  advance. No invented prices, customers or testimonials.
- Legal and contact pages made honest (drafts for review; real contact
  founder@oraone.in); `robots.txt` and sitemap generation hardened so private
  and unapproved pages stay out of the index.
- Studio and auth screens rebuilt to the premium design system.

#### Removed

- Studio screenshot images (`public/media/studio-*.jpg`) and the old logo /
  workspace-preview PNGs. Product framing now uses labelled sample-data
  mockups; see [docs/operations/MEDIA-REVIEW.md](docs/operations/MEDIA-REVIEW.md).

### Phase 1 — Security hardening and public-repo safety (December 2026)

#### Added

- Channel ownership verification; AI metering with model allowlist and spend
  caps; storage quotas; encrypted webhook and Telegram secrets; OpenRouter as
  the only AI provider (reranking is heuristic/local).
- Fail-closed `ENVIRONMENT` handling and production startup checks;
  disabled-user session revocation; hashed OTP, refresh, share and invite
  tokens; cache TTLs.
- Email sign-in codes via Resend (primary) with SMTP fallback.
- CI security gates: gitleaks secret scan (fails on findings), bun audit
  (high/critical) and pip-audit; environment templates with placeholders only.
- Threat model, risk register, feature matrix and legal drafts ported into
  `docs/`.

#### Changed

- Development credentials scrubbed from the repository; seed accounts have no
  committed passwords and the seed script refuses to run outside an explicit
  `development` environment.
- Proprietary all-rights-reserved `LICENSE` for the public repository.
- October 2026 status documents archived under `docs/archive/2026-10-stage-a/`
  and marked superseded; webhook handling made commit-before-ack and
  rate limiting made fail-closed.
