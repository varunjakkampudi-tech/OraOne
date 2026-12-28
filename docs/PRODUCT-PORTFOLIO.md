# OraOne product portfolio

The product numbers are identifiers, not a fixed launch or development sequence. Product 1 is the
active foundational product in this repository. The statuses below describe what the code does
today. They are not a release claim.

Originally checked against commit `e69494d` on branch `feat/product1-launch` (October 2026);
Phase 1 security hardening, Phase 2 (truthful wedge marketing, premium Studio) and
the Stitch theme (off-white canvas, deep teal, marigold accent, Inter everywhere;
owner-approved 23 December 2026, superseding the earlier themes) have landed on `develop` since — see
[CHANGELOG](../CHANGELOG.md). A commit is not a
live service: **OraOne free beta is live.** The free beta is live at [oraone.in](https://oraone.in) with its production backend; sign-up is open with email codes. The public
positioning is deliberately narrower than this internal table: website AI chat + lead capture
is the product offered today; WhatsApp and voice are presented as roadmap, and Telugu as
experimental in the beta, until setup and live testing are done.

## Status labels

- **Built**: the code exists in this repository and has automated tests. It is not a claim that the
  feature is live for customers.
- **Live-needs-account**: the code is built, but a live service needs accounts, mail, provider keys or
  a setup step before a customer can use it.
- **Planned**: not built in this repository.

Viswatra is documented only as the intended portfolio-level brand direction. This repository does not
establish a legal corporate relationship or ownership structure.

## Status by product

| ID  | Product                                          | What the code does today                                                                                                                                                                                                         | Status             | Blockers                                                                                                                                                                                                                                                                             |
| --- | ------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | OraOne AI Chat Platform                          | Website chat and widgets, knowledge documents and search, assistants, leads, booking requests, retention, daily report, the inbox, team, billing foundations, usage and analytics, API keys, webhooks, the configuration console | Live-needs-account | Free beta live at oraone.in with open email-code sign-up. Remaining gates below (channel providers, Telugu testing)                                                                                                                                                                  |
| 2   | OraOne AI Voice Platform                         | Answers calls on a Twilio number, spoken replies (Twilio voice or ElevenLabs), transfer to a team number, outbound call campaigns                                                                                                | Live-needs-account | Needs a Twilio account and a live call test. The voice binding is set in Studio or through the channel API. Live calls not verified                                                                                                                                                  |
| 3   | OraOne WhatsApp Platform (roadmap for customers) | Inbound and reply handling through Twilio or the Meta WhatsApp Cloud API                                                                                                                                                         | Live-needs-account | Needs a Twilio or Meta account. The WhatsApp binding is set in Studio or through the channel API. No approved-template support. Account verification is external                                                                                                                     |
| 4   | Omnichannel Communication Hub                    | One inbox across channels, one customer memory across channels, de-duplication of provider deliveries, STOP handling, Instagram direct messages                                                                                  | Built              | Partial. Staff replies work for website chat; on WhatsApp, SMS and email they are sent only when that channel is configured, and Instagram replies are not delivered. Channel bindings are set in Studio or through the channel API; Instagram needs a Meta account                  |
| 5   | Workflow Automation Platform                     | Manual, schedule and event triggers; AI, knowledge, condition, transform, delay, approval, webhook and send steps; versions                                                                                                      | Built              | Partial. Send steps need channel bindings; email sends use Resend/SMTP when configured. The integration trigger is not fired. Notification steps are recorded only                                                                                                                   |
| 6   | AI Studio & Agent Builder                        | Assistants with instructions, knowledge, versions, playground, analytics and installation; operator helper assistants                                                                                                            | Built              | The wider Product 6 scope is planned: no visual builder and no customer-defined tools                                                                                                                                                                                                |
| 7   | Marketplace                                      | Built-in catalogue: eight agent templates, one workflow recipe, two integration blueprints                                                                                                                                       | Built              | No third-party publishing. Integration blueprints need the provider's OAuth settings on the server                                                                                                                                                                                   |
| 8   | Mobile Applications                              | Not in this repository. A signed message endpoint for a mobile or desktop SDK exists in the code                                                                                                                                 | Planned            | No mobile application code here                                                                                                                                                                                                                                                      |
| 9   | Enterprise Edition                               | Role-based access, platform roles, tenant isolation tests, audit records, the configuration console                                                                                                                              | Built              | Partial. No SSO, SAML, OIDC or SCIM. No enterprise deployment controls. PostgreSQL RLS policies on all 88 ORM tables with FORCE (migrations 0081, 0085), enforcing in production since the 27 December 2026 oraone_app role cutover, in addition to application-level tenant scoping |
| 10  | OraOne OS                                        | The name of the signed-in home page (`/studio`), which lists the product areas and their status                                                                                                                                  | Planned            | Long-term vision. Not a product yet                                                                                                                                                                                                                                                  |

## Capabilities that cut across products

| Capability                                       | Lives in                            | Status             | Blockers                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ------------------------------------------------ | ----------------------------------- | ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Calls (outbound campaigns)                       | Product 2                           | Live-needs-account | Needs an enabled voice binding (set in Studio or the channel API) and a Twilio account. Start places the first call; each Twilio end-of-call callback places the next                                                                                                                                                                                                                                                                                                   |
| Marketing (contact forms, consent and campaigns) | Not a separate portfolio product    | Built              | Partial. Email sends use Resend/SMTP when configured, otherwise they fail with a plain reason. SMS and WhatsApp sends need bindings. Campaigns run inside the request                                                                                                                                                                                                                                                                                                   |
| Leads and import                                 | Product 1                           | Built              | Imported consent is self-attested, and is recorded as such                                                                                                                                                                                                                                                                                                                                                                                                              |
| Integrations (OAuth connect)                     | Product 1                           | Live-needs-account | Each provider needs its own OAuth client on the server. Six providers can connect. Only Google Drive syncs data. Zapier, Make and inbound triggers are not available                                                                                                                                                                                                                                                                                                    |
| Outbound webhooks                                | Product 1                           | Built              | Customer endpoints must be HTTPS and public. All eleven catalogue events are emitted through the transactional outbox: conversation.created, conversation.finished, message.created, document.uploaded, document.processed, website.crawled, workflow.finished, integration.synced, lead.generated, widget.installed and widget.escalation. Delivery is signed (X-OraOne-Signature) with up to five outbox rounds (up to three tries per round) and exponential backoff |
| Configuration console                            | Product 1 (platform administration) | Built              | Saved values depend on the encryption key. Publishing takes effect after an API restart. Most admin panels are live (overview, users, organizations, audit, usage, billing, security, infrastructure, monitoring, errors, products, entitlements, feature flags); the support inbox lists public contact/demo/sales submissions; AI-provider/settings panels point to the configuration console                                                                         |

## Product 1 release gates

The free beta is live at oraone.in. The following evidence is still required for the
remaining scope, and is separate from the code:

- provider accounts, business verification and live tests for WhatsApp, Instagram and
  voice before any of those channels is offered to customers;
- Telugu-language testing with real business documents before it is a released feature;
- a hosted CI run on the commit being released, and owner approval of the release
  commit. A clean working tree is not a release approval.

## Product 1 evidence boundary

The current repository contains code for website agents, chat and public API routes, knowledge
ingestion and retrieval, leads, workflows, integrations, the admin configuration console, billing
foundations, tenant administration, RBAC, widget delivery, and webhook foundations. A similarly named
screen, route, or prototype does not make a future standalone product launched or commercially
available.

Channel-provider, payment and Telugu-release gates remain separate evidence requirements;
the live free beta does not claim those channels.

## Shared ecosystem foundations

The intended future ecosystem may share identity, tenant and project governance, an AI gateway,
billing and usage concepts, design-system components, reusable integrations, unified administration,
and cross-product interoperability. These are architectural direction, not proof that every product or
capability exists today.

Do not publish fictional release dates, customer numbers, or availability claims.
