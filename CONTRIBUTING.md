# Contributing

This repository is public for viewing and evaluation; the code is proprietary
and all rights are reserved (see [LICENSE](LICENSE)). Contributions are
accepted only from people the owner has authorised. Do not change the license
without owner/legal approval.

Read the relevant architecture and security documentation first
([docs/README.md](docs/README.md), [SECURITY.md](SECURITY.md)). Keep tenant
boundaries and PostgreSQL authority intact, and use Conventional Commit-style
messages such as `docs: clarify local setup`. Record user-visible changes in
[CHANGELOG.md](CHANGELOG.md) under **Unreleased**.

For access or licensing questions, email founder@oraone.in.

## Branch workflow

- All work happens on the `develop` branch. Do not create feature or other
  branches unless the owner explicitly changes this rule.
- `main` is updated only when work is ready for release. Production deploys
  are manual, from `main` only (see
  [docs/HOSTINGER-DEPLOYMENT.md](docs/HOSTINGER-DEPLOYMENT.md)).

## Rules

- Never commit secrets, credentials, tokens, real environment values, server
  details, generated output, or local databases. Use the `.env.example`
  templates with placeholders only.
- Never mention the owner's name in UI copy, placeholders, examples or
  documentation; use generic wording.
- Keep public claims truthful: website AI chat + lead capture is the product
  today; WhatsApp, voice calls and Instagram are roadmap and Telugu is experimental in the signed-in beta until live-tested. No invented
  prices, customers, testimonials or availability claims, in code or docs.
- Follow the Stitch design system (deep teal / marigold / off-white canvas,
  Inter everywhere; tokens in `src/styles.css` and
  `src/styles/selected-2026.css`, logo in `src/components/site/Brand.tsx`);
  see [docs/design/README.md](docs/design/README.md) and
  [docs/stitch-ui-tokens.md](docs/stitch-ui-tokens.md). Earlier themes
  (Theme v3 indigo, Ink & Amber) are superseded — do not reintroduce them.
- Development seed accounts have no committed passwords (see
  `backend/scripts/seed_dev_users.py`); never reintroduce well-known
  credentials.

## Checks

Run the checks relevant to your change and document the exact commands and
results in the pull request:

```bash
bun run format:check
bun run lint
bun run typecheck
bun run test
bun run build
cd backend && ruff format --check . && ruff check . && python -m pytest -q
```

End-to-end suites are described in
[docs/guides/TESTING.md](docs/guides/TESTING.md).

Reviewers expect a threat model for auth, RBAC, webhooks, storage, provider
calls, and migrations. Production claims require external evidence.
