# Legal documents

Status: **Published (version 2026-12-21).** The live legal pages are the
plain-language pages in `src/content/site/legal.ts`, served at `/privacy`,
`/terms`, `/cookies`, `/acceptable-use` and `/refund-policy`. They state
retention (account content while the account is active; sign-in codes expire
after five minutes; error and security records are deleted after 30 days;
encrypted backups rotate at the newest 14 daily and 5 pre-deploy copies;
signup-consent and audit records are retained without name or email after
account deletion), processors (Resend for email, OpenRouter for AI answers),
the grievance contact and governing law.

The `*.DRAFT.md` files in this folder are the earlier working drafts kept for
reference. They are not the published text and must not be quoted as the
current policy. `LEGAL-REVIEW-ITEMS.md` records provisions that still merit
owner or counsel review; it does not change the published pages.

Sign-up gate: the approved version identifiers are set on the server with
`LEGAL_TERMS_VERSION`, `LEGAL_PRIVACY_VERSION` and `LEGAL_MARKETING_VERSION`
(currently `2026-12-21`). Any value beginning with `draft` keeps sign-up
closed in production, by design.
