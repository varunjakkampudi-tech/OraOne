# OraOne vision and mission

> **Draft for owner review.** This wording is a proposal, not an approved statement.
> It is built only from existing product statements in this repository (`README.md`,
> `docs/PRODUCT-PORTFOLIO.md`, `docs/architecture/COMPLETE-PLAN.md` and
> `src/content/site/marketing.ts`). It contains no customer claims, results, statistics or
> dates. Do not publish it, or use it on the website or in sales material, until the owner
> confirms it. The open decisions are listed at the end and in the archived `docs/archive/2026-10-stage-a/blocker.txt`.

## Vision (draft)

One AI operating system for every conversation: every channel, every customer and every
follow-up in one place, with an AI that answers from the business's own information and
hands over to its team when a person is needed.

## Mission (draft)

Help businesses answer each enquiry quickly and accurately, using their own documents,
and make sure the people who can act on it see it, with its history.

## Principles

These follow from behaviour the code and the public copy already describe.

1. **Answers come from the business's own material.** The assistant answers from the
   documents the business uploads. When those documents do not cover a question, the
   assistant says so rather than inventing an answer. If the model is unavailable, the
   assistant shows the matching passages and marks them as not generated.
2. **People stay in charge of commitments.** The assistant does not confirm appointments.
   Order-specific problems and requests that need judgement go to a person.
3. **No professional advice.** An assistant for a legal or accountancy practice describes
   the services and what to prepare. It gives no legal or tax advice.
4. **Consent and contact limits are enforced by the system.** Outbound calls, workflow
   messages and campaigns check consent, the do-not-contact list, opt-outs, quiet hours
   and a daily attempt cap before anything is sent.
5. **Honest status.** Every capability is labelled as built, live-needs-account or planned.
   OraOne does not describe a planned or unverified capability as live.

## Where OraOne stands today

This is a status summary, not part of the vision. The detailed status is in
[PRODUCT-PORTFOLIO](PRODUCT-PORTFOLIO.md).

- **Website AI chat + lead capture** is built and is the product offered today. It is not yet
  launched to customers: OraOne is not deployed and there is no production server yet.
  Production needs a server, a mail service for sign-in codes (Resend primary, SMTP
  fallback) and an AI provider account. Billing is off; no paid pricing is announced.
- **Phone, WhatsApp, Instagram and Telugu-language chat** are roadmap for customers.
  Channel code exists in the repository and bindings can be set in Studio or through the
  channel API, but none of them can be switched on for a customer until provider accounts,
  business verification and live testing are done.
- **The omnichannel inbox, workflows and marketplace** are partly built.
- **OraOne OS** is a long-term vision. It is not a product in this repository.

## What this draft does not claim

- No customer numbers, testimonials, results, savings or growth figures. The industry
  examples in the public copy are illustrative workflows, not customers.
- No launch date, availability promise or pricing commitment. Free access is the current
  setting (`ORAONE_FREE_ACCESS_ONLY`), and billing is not part of the offering.
- No statement on data location or on model training. Those need the owner's confirmation
  first (see below).

## Decisions for the owner

1. Confirm or replace the vision and mission wording above.
2. Confirm the target customers. The draft says "businesses" on purpose.
3. Confirm the data statements before they are published: where data will be stored
   (no production server exists yet, so no region can be claimed), and customer data not
   used to train models.
4. Confirm whether "OraOne OS" is the name for the long-term vision, as the portfolio
   currently says.
5. Public copy vs. portfolio: resolved in Phase 2 — `src/content/site/marketing.ts`
   presents website chat + leads as the product and WhatsApp/voice/Telugu as roadmap,
   while the portfolio records the underlying code status. Keep both wordings aligned
   that way; do not upgrade public claims until a channel is live-tested.
