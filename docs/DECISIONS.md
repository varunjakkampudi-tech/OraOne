# Decisions record

Decisions recorded on **18 December 2026**. This file is the durable record for
product, licensing and cost-control choices that other documents (README,
pricing copy, configuration and deployment guides) must stay consistent with.
A decision here changes only by a later dated entry that supersedes it — not by
copy drifting in another document.

A static frontend preview is live at [oraone.in](https://oraone.in) (GitHub Pages) for review only: it has no production backend and no live customer accounts. Sign-up is open in the application (21 December 2026 update below) and becomes usable for customers once the backend is deployed. The preview is not a production deployment.
Nothing below claims a live customer service, a price, or a customer.

## Update — 21 December 2026: sign-up open, legal pages published

Superseding the earlier sign-up-closed / access-by-request wording wherever it
appears below: the legal pages are published (version 2026-12-21) and sign-up
is open in the application — name, email, Terms/Privacy acceptance, then a
one-time code emailed through Resend. Public wording offers free sign-up, not
access by request. Customer accounts become usable when the production
backend is deployed; the static preview has no backend. Billing stays off.

## 0. North star: radical simplicity for every business

OraOne aims to be the simplest way for any business — especially a small,
non-technical owner — to answer customers and capture leads. The test for
every screen and flow: **can a small business owner use this in minutes,
without help?** Consequences, recorded 18 December 2026:

- Plain language in the UI. No jargon where a simple word works
  ("Your documents", "Needs a person", "Test your assistant",
  "Assistant settings"); technical terms live only where developers need
  them (API keys, webhooks).
- One clear path: create assistant → add documents → add to website →
  read inbox and leads. Guided getting-started checklist, sensible
  defaults, one-click actions; advanced options never block the basics.
- Unique within the truth: answers grounded in the business's own
  documents **with citations visitors can see**, honest "I don't know"
  with lead capture instead of invented answers, human replies that
  reach the visitor live, and contact details collected in the chat.
- Complete features without complexity: depth is available (team, API,
  automations) but never required to get value.
- Honesty is part of the product: no invented prices, customers, uptime
  or channel claims; roadmap stays labelled roadmap until live-tested.

## 1. Billing: free beta, no paid checkout

- OraOne runs as a **free beta**. `ORAONE_FREE_ACCESS_ONLY=true` is the
  default, and only the explicit values `false`, `0` or `no` turn free-access
  mode off (`backend/app/services/billing_service.py`). A payment-provider
  secret present in the environment never activates payment processing by
  itself.
- While free-access mode is on there is **no paid checkout**: checkout and the
  billing portal refuse paid upgrades with an honest message, every workspace
  runs on the Free plan, and no mock checkout grants paid entitlements or
  creates paid invoices.
- Pricing copy is honest free-beta / free-sign-up wording only. No paid
  prices are published or promised. Sign-up is open in the application
  (21 December 2026 update below).
- Paid billing is revisited only when **all** of these are ready: counsel-
  approved legal text, a provisioned production server, and a configured
  payment provider. Turning `ORAONE_FREE_ACCESS_ONLY` off before then is not
  a supported configuration.

## 2. AI spend caps on the free plan

Verified against `backend/app/services/billing_service.py` (free-plan limits)
and `backend/app/services/usage_service.py` (metering and dollar caps) on
18 December 2026:

| Cap                | Free-plan value                        | Where it is set                                              |
| ------------------ | -------------------------------------- | ------------------------------------------------------------ |
| AI messages        | 100 per day                            | Free plan `ai_messages_per_day`; fail-closed default 100     |
| AI tokens          | 250,000 per month                      | Free plan `ai_tokens_per_month`; fail-closed default 250,000 |
| Estimated AI spend | US$1 per day, per organization         | `AI_DAILY_USD_CAP` (default `1`)                             |
| Estimated AI spend | US$5 per month, per organization       | `AI_MONTHLY_USD_CAP` (default `5`)                           |
| Default model      | `google/gemini-2.5-flash` (cheap tier) | Safe default model; the free plan's allowed model            |

- The caps are a **hard stop**, not a warning. Usage is reserved against
  every cap before any model request is made; a call that would exceed a cap
  is refused, no model call happens, no counter is charged for the refused
  call, and the user gets an honest message ("Your plan's AI allowance is
  used up for now."). Spend is estimated from catalogue pricing before the
  call and settled to the actual estimate afterwards.
- The dollar caps are **environment-tunable** by the operator via
  `AI_DAILY_USD_CAP` / `AI_MONTHLY_USD_CAP` (USD, per organization; invalid
  values fall back to the defaults). A plan may override them with explicit
  plan limits. Missing plan limits fail closed to the free-tier caps — never
  to unlimited AI spend.
- These caps are cost control for the free beta. They are not a pricing page
  and do not imply a paid tier exists.

## 3. Licence: proprietary, generic holder

- The repository is public with a proprietary, **all-rights-reserved**
  [LICENSE](../LICENSE): publicly visible for viewing and evaluation only,
  and public visibility grants no license to use, copy, modify, distribute,
  sublicense, use in production, or build a competing product.
- The rights holder is named generically as **OraOne** only. No company-entity
  name is claimed anywhere in the LICENSE, README or docs, because no such
  entity has been confirmed. If a legal entity is formed and confirmed, the
  LICENSE holder line is updated deliberately at that point (see
  [licensing audit](LICENSING-AUDIT.md)).
- Licensing inquiries: founder@oraone.in.

## 4. CAPTCHA: Cloudflare Turnstile, optional

- **Cloudflare Turnstile** is the chosen CAPTCHA provider.
- It is **optional and off by default**, behind two environment variables:
  `TURNSTILE_SITE_KEY` (public site key) and `TURNSTILE_SECRET_KEY`
  (server-side verification secret). CAPTCHA is active only when the keys are
  configured.
- With the keys absent, nothing breaks and nothing is silently weakened: the
  existing protections apply unchanged — rate limits on sign-in/code requests
  and passwordless email-code (OTP) sign-in. Once a secret key is set,
  verification fails closed: a missing or rejected token refuses the request.
- Creating the Cloudflare account, registering the Turnstile widget for the
  production domain, and issuing the keys is an **external owner step**. The
  secret key belongs in the server environment file / secret store only and
  is never committed. See [configuration](operations/CONFIGURATION.md) and
  [deployment](operations/DEPLOYMENT.md).

## 5. Conversation assignment does not grant read access

- `assigned_to` on a conversation (and on a lead) is **workflow routing**: it
  records who is responsible for follow-up. It is not an access grant.
- Read access to a conversation stays **owner-scoped**, exactly like the rest
  of the conversation surface: the caller must own the thread in their
  organization, and a conversation belonging to someone else answers 404.
  Assigning a thread to a teammate does not widen who can open it.
- The assignee must be an active member of the conversation's organization;
  assignment to anyone else is refused. Unassigning is setting `assigned_to`
  back to `null`. Assignment and unassignment are audit-logged.
- If shared-inbox access for assignees is ever wanted, it needs its own
  explicit access-control decision and tests — it must not arrive as a side
  effect of the assignment field.

## 6. Email change and session list/revoke

Implemented in this batch (December 2026), as account self-service controls
for the signed-in user only:

- **Email change:** `POST /api/auth/email-change/request` sends a code to the
  new address; nothing changes until `POST /api/auth/email-change/verify`
  confirms that code (consistent with passwordless email-code sign-in). An
  unverified request does not change the sign-in identity, and an address
  already in use is refused. A verified change revokes every session, so all
  devices sign in again with the new email.
- **Session list:** `GET /api/auth/sessions` lists the caller's own active
  sessions (created/last-seen times, user agent, and which one is current) —
  never another user's.
- **Session revoke:** `DELETE /api/auth/sessions/{id}` ends one of the
  caller's sessions; its refresh token is rejected and that device must sign
  in again. Revoking the current session signs this device out. Revocation
  does not delete the account or its data.
- These controls sit alongside the existing account export and account
  deletion controls. They do not change sign-up policy (open in the
  application since the 21 December 2026 update below).

## Related documents

- [README](../README.md) — honest status and what is built vs. roadmap
- [Configuration reference](operations/CONFIGURATION.md) — every environment
  variable, including the caps and Turnstile keys
- [Deployment](operations/DEPLOYMENT.md) — production procedure (no server yet)
- [Licensing audit](LICENSING-AUDIT.md) — licence surfaces and open items
- [Changelog](../CHANGELOG.md) — user-visible changes under Unreleased
