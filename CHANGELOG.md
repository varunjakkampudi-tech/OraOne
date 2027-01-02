# Changelog

All notable changes to OraOne are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). OraOne is in free beta. The free beta is live at [oraone.in](https://oraone.in). Everything below is under **Unreleased** until the first release is tagged.

## [Unreleased]

### System-design audit: capacity guard, sliding-window limits (2 January 2027)

- Capacity arithmetic is now executable (`app/services/capacity.py`):
  startup refuses a worker/pool layout whose peak Postgres connections
  exceed 80% of `POSTGRES_MAX_CONNECTIONS`, and
  `docs/architecture/SYSTEM-DESIGN.md` records the capacity numbers plus
  the measurable triggers for replicas, sharding, Kafka and a cache
  cluster (all deliberately deferred at current scale).
- Rate limiting uses a sliding-window estimate instead of a fixed window
  (no more 2× burst across a window boundary), returns an accurate
  `Retry-After`, and sends `X-RateLimit-Limit/Remaining/Reset` headers.
- `Idempotency-Key` values are bounded (≤255 printable ASCII characters);
  oversized or spaced keys are refused with 400.
- Postgres sessions now carry `statement_timeout` (30 s), `lock_timeout`
  (5 s) and `idle_in_transaction_session_timeout` (60 s), env-tunable, so
  one stuck query cannot hold a pooled connection indefinitely.
- Caddy load-balances the API with `least_conn`, an active liveness
  health check and passive failure ejection, ready for extra backend
  replicas. No migration.

### Streaming voice transport, off by default (2 January 2027)

- AI voice calls can now use a low-latency streaming transport
  (Twilio ConversationRelay) instead of waiting for a finished transcript,
  answer and speech file on every turn: end-of-turn detection delivers the
  caller's sentence sooner, the answer streams sentence by sentence into
  ElevenLabs speech synthesis, and speaking over a reply interrupts it.
  Per-turn latency (transcript end, first model token, first sentence,
  first audio) is logged in structured form and stored on the reply
  record. The transport is off unless `VOICE_STREAMING_ENABLED=true` and
  every required setting validates; the standard Gather flow remains the
  default and the automatic fallback when a streaming session fails, and
  disclosure, consent, caps, metering, handoff and opt-out behaviour are
  unchanged. The WebSocket handshake signature and a signed per-call
  session token are both verified fail-closed. Voice remains "Coming
  soon" publicly; enabling the transport needs the live checks in
  `docs/operations/AI-CALLING-PILOT-RUNBOOK.md`, including re-pricing the
  per-minute cost estimate. No migration.

### Voice naturalness, tuning and per-turn latency (2 January 2027)

- Spoken replies now follow one short, natural Indian-English style:
  the voice persona prompt and a deterministic post-processor cap a
  reply at two short sentences by default, remove citations, markdown,
  links and currency symbols before speaking, and can add one short
  acknowledgement ("Sure,") only when the operator enables
  `VOICE_BACKCHANNEL_ENABLED` (off by default). Sentence/character caps
  and the acknowledgement phrases are env-configurable.
- ElevenLabs voice settings are env-tunable with clamped, sane defaults
  (`ELEVENLABS_STABILITY` 0.45, `ELEVENLABS_SIMILARITY_BOOST` 0.75,
  `ELEVENLABS_STYLE` 0.15, `ELEVENLABS_SPEED` 1.0,
  `ELEVENLABS_USE_SPEAKER_BOOST` on); invalid values fall back to the
  defaults instead of failing a call.
- A tenant-safe, hash-keyed TTL cache for pre-rendered greeting and
  common-phrase audio: keys bind tenant, voice, model and tuning
  fingerprint, so tenants never share audio and a tuning change never
  serves stale audio. Pre-rendering reports rendered/failed counts
  honestly. The speech pipeline supplies the renderer; no call is made
  by this change itself.
- The Monitoring page gains a voice turn latency panel
  (`GET /api/super-admin/voice/latency`, platform-admin only,
  audit-logged, read-only) over recorded voice conversations: newest
  turns with recorded model-generation latency, average/median/p95/
  slowest summary, and an honest empty state before any voice turn is
  recorded. Turns without a recorded latency show no value and are
  excluded from the summary; transcript text and caller details are
  never returned. Reply generation latency is now recorded on each
  agent message so future voice turns carry it. No migration.

### Audit trail persistence and lead de-duplication fixes (2 January 2027)

- Buffered audit records now persist reliably under row-level
  security: the flush groups records by organization and stamps the
  tenant (or platform service) context each group requires, restoring
  the caller's context afterwards, and one organization's failure no
  longer blocks every other record. Previously the flush inserted on
  an unstamped session, every insert violated the `audit_logs`
  policy, and the whole batch was re-queued forever.
- Lead capture de-duplicates by organization + normalized phone
  number across voice, chat, widget, manual creation and contact
  import: a caller who already exists as a consented lead merges into
  that lead (consent record preserved, conversation attached) instead
  of creating a second cold lead. A new enquiry after a won/lost lead
  starts fresh but inherits the consent/opt-out record. No migration.

### Teach from an unanswered question (2 January 2027)

- Each item in the "Needs your reply" queue can now be taught to the
  assistant in one action: the visitor's question and the team's
  answer are added to a knowledge base as a question/answer document
  (`POST /api/escalations/{id}/teach`, leads-write and
  knowledge-write permissions, scoped to the escalation's
  organization and project) and prepared for answers through the
  same pipeline as an upload. The answer is prefilled from the
  team's latest human reply when there is one (internal notes are
  never used), a knowledge base is chosen automatically or picked
  from the eligible list, and resolving the item is an explicit
  option because the visitor may still need a reply. Repeating the
  same teach returns the existing document; a different answer
  after teaching is refused so the taught document is edited in
  Knowledge instead. The escalation records the taught document,
  who taught it and when (migration `0103`); the audit record holds
  ids only, and visitor contact details never enter the document.

### Auxiliary AI cost recording in the admin console (2 January 2027)

- Model calls that produce no reply message — conversation titles,
  follow-up suggestions, scope classification, embeddings, workflow
  AI steps and simulations — now record one `ai_auxiliary_calls` row
  per settled call (migration `0102`): purpose, model, tokens and
  catalogue cost, labelled recorded with a provider token split or
  estimated at the reserved amount. The AI Models page shows
  auxiliary calls and cost, a by-purpose breakdown and total
  recorded cost (reply plus auxiliary) beside reply cost. Calls
  settled before recording began are not backfilled, so older
  windows remain a floor; an unreadable store reads not recorded,
  never zero. Hourly error buckets and backup-status records
  already existed and were not duplicated.

### Membership pagination, responsive photos, perf gate (2 January 2027)

- Team members, invitations and the collaboration member directory are
  now paginated (`limit`/`offset`, bounded page sizes, `total` is the
  full count). The web client pages through all results by default, so
  screens still show the whole team; explicit page params fetch one page.
- Responsive 480w WebP photo variants with `srcSet`/`sizes` are built
  and verified locally but deferred from this release: the binary
  variants cannot travel through the current text-only push route, so
  they ship once uploaded through an approved binary route. Public
  pages keep serving the existing full-size photos until then.
- Added a dependency-free performance budget gate
  (`scripts/perf-gate.mjs`, `perf-budgets.json`) measuring LCP, CLS,
  long-task time, transferred bytes and requests at a phone viewport
  against a production build. It is not Lighthouse. The CI job is
  prepared in `docs/operations/CI-PERF-PATCH.md` for application through
  the GitHub web UI; the seeded-admin journey already runs in CI and
  gained a local runner script. No migration.

### Security event detail in the admin console (2 January 2027)

- Each recorded security event on the Security page can now be opened
  on its own (`GET /api/super-admin/security/events/{event_id}`,
  platform-admin only, audit-logged, read-only): severity, type,
  title, triage status with acknowledgement/resolution actors and
  note, organization and recorded user ids, IP address, user agent
  and timestamps. The event's free-form description and metadata are
  detection detail that can carry payload content, so they are never
  returned. An event that does not exist answers 404; a store that
  cannot be read answers 503 rather than pretending the event is
  absent. Assigning an event to an operator is not offered. No
  migration.

### Legal document detail in the admin console (2 January 2027)

- Each signup document on the Legal & Privacy page can now be opened
  on its own (`GET /api/super-admin/legal/{document}`,
  platform-admin only, audit-logged, read-only): every recorded
  version with granted/declined counts and its share of recorded
  accounts, recorded answers by UTC calendar month over the trailing
  12 months (current month partial, older answers counted
  separately), and how many accounts with consent records have no
  record for that document. Aggregates only — no account identities,
  and accounts created before consent recording began are not
  counted. A document that is not a signup document answers 404; a
  store that cannot be read answers 503 rather than pretending the
  document has no recorded consent. Nothing is approved, edited or
  sent from the console. No migration.

### Invoice record detail in the admin console (2 January 2027)

- Each invoice record on the Billing page can now be opened on its
  own (`GET /api/super-admin/invoices/{invoice_id}`, platform-admin
  only, audit-logged, read-only): the record's fields, its
  organization (including whether that organization is deleted), the
  linked subscription as it stands now — plan, status, billing cycle,
  current period and cancellation flag — and the organization's
  invoice totals per currency and status. A record with no linked
  subscription, or one whose subscription row no longer exists, says
  so plainly. Provider identifiers and hosted invoice URLs are never
  returned. A record that does not exist answers 404; a store that
  cannot be read answers 503 rather than pretending the record is
  absent. Nothing is created, charged, voided or sent, and no invoice
  document is generated — billing stays off in the free beta. No
  migration.

### Automation run drill-down in the admin console (1 January 2027)

- The Automation page now lists recorded customer workflow runs
  across every organization, newest first, below the existing summary
  (`GET /api/super-admin/automation/runs`, platform-admin only,
  audit-logged, read-only), with a status filter, whole-store counts
  by status, and a per-run step timeline
  (`GET /api/super-admin/automation/runs/{run_id}`) showing each
  recorded step's type, status, timing and error. Run and step
  inputs, outputs and step configuration are customer content and are
  never returned to the admin console, recorded error text is
  truncated, and step rows are capped with truncation stated. A run
  that does not exist answers 404; a workflow store that cannot be
  read is reported as unavailable (503 on the detail view), never as
  an empty run list. No pause control is offered: what pausing a
  customer workflow from admin should do to queued and running runs
  is an owner decision, so the drill-down stays read-only. No
  migration.

### Stale recorded-backup alert (1 January 2027)

- The five-minute operational-alert evaluation now also evaluates
  recorded backups: it fires the `backup_stale` alert when recorded
  backup runs exist but the latest attempt failed, or the last
  successful backup is older than the 36-hour staleness threshold
  the Backups page already shows, and resolves it when a fresh
  success is recorded. A backup that has never been recorded is a
  setup state and neither fires nor resolves the alert, and
  unreadable backup records change nothing. Operator paging follows
  the same webhook rules as every other alert; with no webhook
  configured the alert is recorded in the console only. No migration
  and no backup recording is switched on by this change.

### Cohort retention and activation funnel in the admin console (1 January 2027)

- The Platform Analytics page now shows weekly signup cohorts with
  retention and a nested activation funnel (organization created ->
  assistant created -> first conversation -> first lead, with median
  days to first assistant and first conversation) from
  `GET /api/super-admin/analytics/cohorts` (platform-admin only,
  audit-logged, 4-26 week window, aggregate counts only). Retention
  counts an organization as active in a Monday-start UTC week when at
  least one conversation was recorded for it that week; the current
  week is marked partial, and empty cohorts show no percentage.
  Acquisition channel is not recorded at signup, so the panel states
  that plainly instead of presenting a channel funnel, and weekly
  sign-in retention is not shown because only each user's latest
  sign-in time is stored.

### Invoice records in the admin console (1 January 2027)

- The Billing page now lists the invoice records that already exist
  (`GET /api/super-admin/invoices`, platform-admin only, audit-logged,
  read-only), newest first, with search by number, organization or
  description, a status filter, paging, and totals for the whole
  filtered set in exact minor units per currency and status. A CSV
  export of the same filtered set
  (`GET /api/super-admin/invoices/export.csv`) is capped at 1,000
  records, states in a response header when it was cut short, and is
  audit-logged with its row count; search text is never audit-logged.
  Provider invoice identifiers and hosted invoice URLs are not exposed.
  Free beta collects no payment and issues no invoice, so no records
  is the expected state today; the view creates, charges, voids and
  sends nothing, generates no invoice document, and calls no payment
  provider.

### Recorded retention prune passes in the admin console (1 January 2027)

- Each successful daily retention prune pass now records itself
  (`retention_prune_runs`, migration `0101`, service-only RLS) in the
  same transaction as the deletes it counts: started/finished times,
  total removed and removed counts per operational record set —
  counts only, never record content. A failed pass rolls its deletes
  back and records nothing, and run history older than 400 days is
  deleted by the pass itself. The Legal & Privacy retention panel
  shows the latest recorded pass (finished time and records removed)
  from `GET /api/super-admin/retention`, or states plainly that no
  pass has been recorded yet; passes that ran before recording
  existed were in the worker log only and are not backfilled, so an
  ageing latest recorded pass means passes are failing or the worker
  is down. Prune windows, row sets and order are unchanged, and
  pending or processing webhook outbox rows are still never pruned.

### Retention status in the admin console (31 December 2026)

- The Legal & Privacy page now shows the retention status of
  operational records (`GET /api/super-admin/retention`,
  platform-admin only, audit-logged, read-only): per record set the
  retention window (error events and completed webhook outbox rows
  30 days; failed outbox rows, inbound message receipts, API request
  logs and hourly request buckets 90 days), how many records exist,
  how many are past their window awaiting the next daily worker
  prune pass, and the oldest record. The counts use the same target
  definitions the prune pass deletes by, shared in one place, so the
  console cannot report a different rule from the one that deletes.
  Pending or processing webhook outbox rows are undelivered work and
  are never pruned or counted; customer and business data is never
  pruned by this pass. The view deletes nothing, and the last prune
  pass time and removed counts are stated as not recorded in the
  database (worker log only) rather than guessed.

### Support reply drafts in the admin console (31 December 2026)

- The console Support page now records reply drafts against a
  request (`support_ticket_replies`, migration `0100`, service-only
  RLS): a platform administrator composes a subject and message
  behind a confirmation dialog, the draft is stored with its author
  and time, the draft history lists newest first, and a draft can be
  copied into the team mailbox. Reads and writes are audit-logged
  without the draft text. Nothing is sent from the console — every
  draft is labelled "Draft — not sent" — because the only configured
  mail sender is the sign-in code identity and sending customer
  replies needs a decision on the support sender identity (and
  where customer answers are read) first. Sending still happens
  from the team mailbox.

### Privacy request queue in the admin console (31 December 2026)

- The Legal & Privacy page now carries a data-subject request queue
  (`data_subject_requests`, migration `0099`, service-only RLS): an
  administrator records each access, export, correction, deletion or
  consent-withdrawal request that arrives through the team mailbox,
  the contact form or account settings — there is no public intake
  form — and moves it through identity verification and in progress
  to completed or rejected, with assignment to a platform
  administrator, search/type/status filters, counts by status and
  an overdue count. Identity must be marked verified (who and when
  are recorded; verification itself happens outside the system and
  no identity documents are stored) before work starts, closing
  requires a note saying what was done or why the request was
  refused, repeats are idempotent, and every change is confirmed
  and audit-logged without requester details. The queue tracks the
  work only: completing a row never exports, corrects or deletes
  data by itself — the work happens through the existing account
  controls. The due date is an internal 30-day operating target
  from receipt, labelled as such, not a legal deadline.

### Seeded-admin end-to-end journey for the admin console (31 December 2026)

- The admin console now has a real-backend end-to-end journey
  (`e2e/admin-journey.spec.ts`) wired to run in the same CI job as the
  user journey (the workflow update is ready to apply; until it lands
  the spec skips in CI for lack of the seeded-admin credentials): accounts seeded by `backend/scripts/seed_dev_users.py`
  with fresh random passwords generated per run (never committed)
  prove the signed-out refusals (401), the ordinary-user refusal
  (403 and the restricted console gate), the seeded super admin
  opening the live console, the user/administrator directory, SLO
  and legal endpoint shapes, and a public contact submission moving
  through the support-ticket workflow into the audit log. The
  journey is fail-closed: it skips without explicit opt-in, refuses
  to run against a non-local origin, and can only sign in where the
  development-only password login is enabled — which the backend
  itself refuses outside `ENVIRONMENT=development`, as does the
  seed script (both now pinned by tests). No production behaviour
  changes.

### Twilio API key support for REST calls (31 December 2026)

- Twilio REST calls (placing and fetching calls, sending SMS/WhatsApp
  replies and verification codes) now prefer an API key pair
  (`TWILIO_API_KEY_SID` / `TWILIO_API_KEY_SECRET`, both or neither) when
  set, falling back to the account SID + auth token. The account SID
  stays required because it is part of every REST URL. Inbound and
  status webhooks still need a valid `TWILIO_AUTH_TOKEN`: Twilio
  computes `X-Twilio-Signature` with the account auth token and an API
  key secret cannot validate it, so webhook verification is unchanged
  and still fails closed, production startup still requires the auth
  token whenever any `TWILIO_*` setting is set (and refuses a half-set
  API key pair), and calling still refuses to start without it. The
  configuration registry, env templates, provider config check, admin
  secrets inventory and operations listings, and the operations docs
  and calling pilot runbook cover the new settings.

### Availability and latency SLOs in the admin console (31 December 2026)

- The console Monitoring page now tracks two internal operating
  targets (SLOs) measured from the persisted hourly request buckets:
  availability of at least 99.5% of observed requests without a
  server (5xx) error — the complement of the existing below-0.5%
  error-rate target — and mean response duration at or below the
  latency alert threshold (default 1000ms). Trailing 24-hour, 7-day
  and 30-day windows show the met/breached verdict, the error budget
  allowed, consumed and remaining, mean and slowest latency, and how
  many hourly buckets the window actually covers
  (`GET /api/super-admin/slo`, platform-admin only, audit-logged,
  aggregates only). This is request-success measured inside the
  platform, not an external uptime probe: downtime during which no
  request reaches the platform is not visible, client (4xx)
  responses count as available, and a window with no recorded
  requests shows no data, never 100%. It is an internal target, not
  a public uptime commitment.

### Legal versions and recorded consent in the admin console (30 December 2026)

- The console Legal & Privacy page now shows the document version
  stamps shown at signup (Terms of Service, Privacy Policy and the
  optional marketing choice) with their approved state, and the
  aggregate record of what people accepted when their account was
  created: recorded accounts, granted and declined counts per
  document and per version, how many records sit on the current
  version versus older ones, and first/last recorded times
  (`GET /api/super-admin/legal`, platform-admin only, audit-logged,
  aggregates only). Counts cover recorded signups only — accounts
  created before consent recording began have no records and are
  not counted. A draft or empty version is shown as not approved;
  the console cannot approve or edit legal text. No cookie consent
  state is recorded, because the site sets essential cookies only;
  marketing consent is the optional signup choice, not a cookie
  choice.

### Support-ticket SLA tracking in the admin console (30 December 2026)

- The console Support page now tracks each request against two
  targets from when it was received: start work within 24 hours and
  resolve within 72 hours. Every request shows its current clock and
  deadline (breached, due soon, within target, resolved within or
  after target, or unknown when the stored times cannot decide), the
  page counts requests by SLA state, and the list can be filtered by
  SLA state. Only the current state's clock is measured — a late
  start is not retained once work begins, because only the latest
  status change is stored. Replying still happens from the team
  mailbox; there is no in-console reply.

### Per-user detail in the admin console (30 December 2026)

- The console Platform users page now opens a read-only detail for one
  registered account (`GET /api/super-admin/users/{id}`, audit-logged,
  unknown or deleted accounts answer 404): identity and account state,
  workspace memberships with their stored role and status, plan and
  subscription status, and recorded usage. Usage is recorded per
  workspace, so totals cover the workspaces the account is an active
  member of and are labelled that way, never as the person's own
  activity. The membership list shows the first 100 rows; counts and
  usage always cover every membership.

### Per-user account controls in the admin console (30 December 2026)

- The console Platform users page now offers account controls for each
  registered account: change the platform role (admin / manager /
  user), suspend the account (every session is revoked), reactivate
  it, or sign it out everywhere without changing its status. Every
  change asks for confirmation, is recorded in the audit log by the
  server, and the list reloads from the server afterwards. The server
  refuses controls on the caller's own account, on super administrator
  accounts, and on peer administrators when the caller is an admin; a
  failed session revocation is reported instead of claimed, and
  sign-out answers 503 when sessions could not be revoked.

### Administrator directory for ticket assignment (30 December 2026)

- The Super Admin API gains `GET /api/super-admin/administrators`, a
  searchable, paginated directory of platform administrators only
  (identity fields, audit-logged, platform role re-checked server-side
  on every request). The console Support page now loads its assignee
  options from this directory in full, so every administrator can be
  picked however many user accounts exist; suspended administrators
  stay listed so existing assignees still resolve to a name, while
  only active administrators can be assigned. Status controls keep
  working if the directory cannot load.

### Support ticket controls in the admin console (29 December 2026)

- The console Support page now offers the ticket workflow controls:
  start a new request, resolve an in-progress one with an optional
  resolution note, reopen a resolved one, and assign or unassign an
  active platform administrator. Every change asks for confirmation,
  is recorded in the audit log by the server, and the list reloads
  from the server afterwards, so the status and assignee shown are
  always the stored state; a refused move keeps the dialog open with
  the server's message. The page also filters by ticket status and
  assignee, shows counts by status, and shows who last changed each
  ticket and its resolution note. Replying still happens from the
  team mailbox — there is no in-console reply or SLA tracking yet.

### Support ticket status and assignment (29 December 2026)

- Contact, demo and sales submissions now carry a ticket workflow
  (migration `0098_support_ticket_workflow`): status
  `new` → `in_progress` → `resolved` with reopen back to in progress,
  assignment to a platform administrator (starting work auto-assigns
  the acting administrator when nobody is assigned), who last moved
  the status and when, and an optional resolution note. The Super
  Admin API gains audit-logged start/resolve/reopen/assign endpoints
  (invalid moves answer 409, repeats are idempotent, assigning a
  non-administrator, suspended or deleted account is refused), the
  support list filters by status/assignee and reports counts by
  status, and console-health reports ticket counts by status.
  Replying still happens from the team mailbox — there is no
  in-console reply or SLA tracking yet.

### Latency alerting from recorded response durations (29 December 2026)

- Hourly request buckets now also aggregate measured response
  durations (migration `0097_request_bucket_latency`): sample count,
  summed milliseconds and the slowest single response per UTC hour,
  flushed by every worker in the same atomic bucket upsert as the
  request/error counts. A new `latency_breach` operational alert
  fires (severity medium) when the average recorded duration over
  the trailing two hourly buckets exceeds the threshold — default
  1000ms across at least 100 measured responses, configurable with
  `ORAONE_LATENCY_ALERT_THRESHOLD_MS` (`0` disables latency
  alerting) — and resolves at or below it on sufficient samples.
  Buckets recorded before duration capture hold zero samples and
  decide `insufficient_data`, never a fabricated average; a quiet or
  unreadable window never resolves a firing alert. The condition
  runs in the scheduled five-minute evaluation and the console
  "Evaluate now" pass, pages through the same operator webhook with
  its measurements allowlisted into the payload, and is runnable on
  its own from the Super Admin API (audit-logged). With no operator
  webhook configured it is recorded only, like the other alerts.

### Operational alerts panel in the admin console (29 December 2026)

- The Errors page in the platform admin console now lists recorded
  operational alerts (error-rate breach, stale worker, unacknowledged
  security events) with severity, status, occurrence count, last
  evaluation and the exact operator-paging outcome — including an honest
  "recorded only, nobody was paged" state while no operator webhook is
  configured. "Evaluate now" runs every alert evaluation immediately
  (confirmation dialog, audit-logged) and reloads the list from the
  server.

### Operator paging and scheduled alert evaluation (29 December 2026)

- Operational alerts now page an operator. Evaluation of all three
  conditions (error-rate breach, stale worker, unacknowledged
  security events) runs every five minutes in the background worker
  and API processes — one advisory-lock runner per pass, so a dead
  worker is still evaluated by an API process — and transitions POST
  a small JSON payload (alert kind, severity, counts, timestamps) to
  the generic HTTPS webhook in `ORAONE_OPERATOR_ALERT_WEBHOOK_URL`:
  firing, severity escalation, a still-firing reminder after the
  one-hour cooldown, and resolution after a firing page. Delivery
  outcome is recorded on the alert row (migration
  `0096_operational_alert_paging`) and readable from the Super Admin
  alerts API. With no webhook URL configured, alerts are recorded
  only and the outcome reads `not_configured` — nobody is paged
  until the operator sets the URL. Interval and cooldown are
  configurable (`ORAONE_ALERT_EVALUATION_INTERVAL_SECONDS`,
  `ORAONE_OPERATOR_ALERT_COOLDOWN_SECONDS`).

### Inbound call settling (29 December 2026)

- An ended inbound call now settles its admission reservation to the
  actual duration reported by the call-end status callback
  (`/api/voice/status`, migration `0095_inbound_call_settling`): the
  minute and spend caps count the actual billed minutes, so a short call
  frees the unused headroom and a call that ran past its reservation
  counts the overage in full. Settling is idempotent for retried
  callbacks, a conflicting repeat is refused without overwriting, and any
  invalid or missing report leaves the full reservation counting. Cost is
  stored as reported by the provider when available, otherwise priced at
  the configured estimated per-minute rate and marked as estimated; with
  no rate configured only duration and minutes settle. The business
  number's status callback must point at `/api/voice/status` for settling
  to receive call-end reports.

### Stale-signal alerts: worker staleness and unacknowledged security events (29 December 2026)

- Two more conditions now record alerts in `operational_alerts`
  alongside the error-rate breach. A stale background worker
  (heartbeat rows exist but none within the 90-second threshold)
  fires the `worker_stale` alert; a recent heartbeat resolves it,
  and a worker that has never reported fires and resolves nothing.
  High/critical security events left open and unacknowledged for
  over 24 hours fire the `security_unacknowledged` alert (critical
  severity when an aged critical event is present; acknowledged,
  resolved and lower-severity events never count), resolving once
  none remain aged. Platform admins can run both evaluations, or
  every alert evaluation in one pass, from the Super Admin API
  (audit-logged). Operator paging and scheduled evaluation for
  these alerts are covered by the entry above.

### Operational alerts and error-rate breach evaluation (29 December 2026)

- The platform now records operational alerts in `operational_alerts`
  (migration `0094_operational_alerts`, service-only RLS): one row per
  condition, firing while it holds, resolved when it clears, reopened
  on recurrence. The first condition is the server error rate: an
  evaluation over the trailing two hourly request buckets (current
  partial hour plus previous complete hour) against the 0.5% target,
  with a 100-request minimum-volume floor, fires or resolves the
  `error_rate_breach` alert; a quiet or unreadable window never
  resolves a firing alert. Platform admins can list alerts and run
  the evaluation from the Super Admin API (audit-logged). Operator
  paging and scheduled evaluation are covered by the entry above;
  the buckets store no latency, so there is no latency alerting.

### Persisted hourly request buckets (28 December 2026)

- The Super Admin error rate is now platform-wide and survives
  restarts: every worker flushes batched request counts into hourly
  buckets (`request_hourly_buckets`, migration
  `0091_request_hourly_buckets`) with an atomic upsert, and the
  Monitoring page measures the below-0.5% server-error target over the
  trailing 24 hourly buckets with a 7-day figure alongside. With no
  requests recorded yet it still says "No data yet", never 0%;
  per-worker counters remain a labelled fallback. Recording is
  fail-open and never affects responses. Breach alerting is not built
  yet — there is no operator alert webhook — and stays on the console
  checklist.

### Worker heartbeat (28 December 2026)

- The background worker process now records a heartbeat every
  30 seconds (migration `0092_worker_heartbeats`, service-only RLS):
  worker name, hostname, pid, application version, start time and
  last-seen time. The Super Admin Monitoring, Automation and
  Infrastructure pages report the worker as alive only while a
  heartbeat is under 90 seconds old, stale when heartbeats have
  stopped, and never seen before the first heartbeat — it is no
  longer reported as unknown forever, and never as operational
  without proof. Heartbeat writes are fail-open: a database problem
  can never stop scheduled workflows or webhook delivery.

### Security event triage (28 December 2026)

- Security events in the Super Admin console now have an operator
  workflow: open → acknowledged → resolved (migration
  `0093_security_event_triage`), with a status filter, status badges,
  confirmation before each change, and an optional resolution note.
  Only platform administrators can acknowledge or resolve, every change
  is audit-logged, repeating a step is safe, and events recorded
  before this change start as open — never implied handled.

### Backup status records (28 December 2026)

- The Super Admin Backups page now reads host-recorded backup and
  restore-drill outcomes (migration `0090_backup_status_records`)
  instead of only reporting whether the app process can see the backup
  directory: last successful backup and drill, age, size, location
  label, and explicit staleness warnings (36 hours / 35 days). No
  record shows as never recorded — unknown, never a claimed success.
- `scripts/backup.sh` and `scripts/restore-drill.sh` record each run
  when `ORAONE_BACKUP_STATUS_URL` and `ORAONE_BACKUP_STATUS_TOKEN` are
  set (same token in the backend environment; recording fails closed
  without it and never fails the backup itself). Platform admins can
  also record a manual outcome, audit-logged. No path or passphrase
  location is stored.

### Inbound call metering (28 December 2026)

- Answered inbound voice calls now count against the same hard minute and
  spend caps and kill switch as outbound calls. Admission writes a durable
  metering record (migration `0089_inbound_call_usage`) reserving the
  maximum call length before the greeting is served, idempotently by
  provider call id, and refuses the call when either cap is reached or
  metering cannot be recorded. Speech turns for unmetered calls, or past
  the maximum call length, end the call.

### Complete AI reply cost recording (28 December 2026)

- Every assistant reply now stores its cost: workspace chat (including
  streamed and regenerated replies), website widget, messaging channels
  and the public API write `cost_usd` with an explicit status —
  recorded from provider token usage, estimated for streamed replies,
  zero when no model produced the reply, or marked unavailable when the
  model reported no token split instead of showing an invented figure.
- The admin AI Models page measures cost coverage against AI replies
  only, so customer and team-written messages no longer understate it.

### Super Admin console health (28 December 2026)

- The admin Monitoring page now measures the server error rate against
  the below-0.5% target from real request counters and recorded error
  events; with nothing observed yet it says "No data yet" instead of
  showing a false 0%.
- New admin pages: Automation (workflow and run counts), Backups
  (backup visibility and age, honestly reported when backups cannot be
  seen from the app), and Legal & Privacy (links to the live public
  policy pages). The AI Models page now shows real message, token and
  stored-cost totals.
- Infrastructure status no longer reports services as operational
  without a probe: probed, configured, not-configured and unknown are
  shown separately. Billing shows real invoice counts with the
  free-beta position stated.
- A 20-section Super Admin console checklist with honest completeness
  per section lives in `docs/operations/SUPER-ADMIN-CONSOLE-CHECKLIST.md`.

### Premium email templates (28 December 2026)

- Every OraOne email — sign-in and email-change codes, team invitations,
  lead, booking and escalation alerts, daily results, newsletter
  confirmation and workflow messages — now uses one branded design in the
  deep teal and marigold theme, readable on mobile and in dark mode, with
  a plain-text version of the same message and working links throughout.
- Channel verification codes now use the same branded email instead of a
  plain unformatted message.
- Welcome, security-alert and billing email designs are ready for their
  flows. Billing wording states the free-beta position plainly: no
  payment has been taken and nothing is due.

### Owner alerts and public config cache (28 December 2026)

- New leads, booking requests and unanswered visitor questions now also
  appear as in-app notifications for workspace owners and admins, even when
  no email provider is configured. Each alert appears once per person, and
  lead/booking alert email is capped per workspace per hour so a flood of
  submissions cannot flood inboxes; the leads themselves are always stored.
- The public widget loader config is cached briefly in the shared cache, so
  busy embedding sites load the widget faster. Chat still checks the live
  widget on every message, so pausing a widget takes effect immediately
  where it matters.

### Security and environment-leak hardening (28 December 2026)

- Log and error scrubbing now also removes URL passwords, token-bearing
  link paths, JSON-shaped secret pairs and the credential shapes of the
  providers the platform uses.
- The admin configuration console validates each value against its key
  (endpoint URLs, CORS origins, trusted proxies, switches and numeric
  limits), and production startup refuses a plain-HTTP provider
  endpoint, placeholder optional secrets and the public test encryption
  key.
- The web build refuses secret-named `VITE_` variables and never
  publishes source maps; Docker build contexts exclude credential
  files. Full record: `docs/security/ENV-LEAK-AUDIT-2026-12-28.md`.

### Reliability hardening (28 December 2026)

- The background worker now watches every loop it owns by name — including
  the workflow scheduler and webhook delivery, which previously ran
  unwatched. If any loop dies or fails to start, the worker exits so it is
  restarted whole instead of looking healthy with one job silently stopped.
- API worker count is pinned to the server container limits (2 workers for
  the default 1 CPU / 1 GB) instead of the host's core count, and empty
  server settings in the templates no longer risk a failed start.
- Old operational records are now cleaned up daily: completed webhook
  deliveries after 30 days, failed deliveries, inbound-message receipts and
  API request logs after 90 days. Undelivered webhooks are never deleted.
- The operations runbook gained an incident section: severity levels, a
  customer message template, provider-outage, disk-full, database
  connection, and TLS-expiry procedures, recovery objectives, and a
  postmortem checklist.

### Route inventory and page caching (28 December 2026)

- The route inventory now lists every page, including the home page,
  the signed-in studio, and the platform analytics, beta flags and
  system logs admin pages, so search, sitemap and preview generation
  stay in step with the real routes. A test fails if a page is ever
  added without an inventory entry again.
- Public marketing pages now carry a short browser cache lifetime so
  repeat visits load faster; signed-in, account and admin pages are
  explicitly marked never to be stored by any cache.

### Leads CSV export (28 December 2026)

- Leads can now be downloaded as a CSV file from the Leads page
  (**Export CSV**), for Excel, Google Sheets or another CRM. The export
  follows the current status filter and the same workspace scoping and
  permission as the lead list, is capped at 10,000 leads per download,
  and neutralises spreadsheet formulas in visitor-supplied fields so the
  file is safe to open. Your leads are yours to take with you.

### AI calling guardrails (28 December 2026)

- Voice calling now stays off unless it is explicitly enabled on the
  server with a hard per-organization minute cap, a hard spend cap and a
  per-minute cost estimate all set. A kill switch stops new calls and ends
  in-progress conversations at the next speech turn, each call has an
  enforced maximum length reserved against the caps before dialing, and a
  campaign pauses instead of retrying when a cap is reached.
- Call openings disclose that the caller is speaking with an AI assistant
  and that the conversation may be transcribed and stored; outbound calls
  also state the opt-out route. Audio recording stays off.
- The pilot runbook documents the caps, kill switch procedure, consent
  script, India compliance checklist, payment conditions and the metrics
  report required before any further spend. Voice calls remain
  "Coming soon" in the product.

### Inbox quick replies and comparison clarity (28 December 2026)

- The team inbox reply box now offers quick-reply starters (checking,
  ask for phone, timing, price follow-up, booking, closing). A starter
  only fills the box for editing — bracketed parts are prompts to
  replace — and nothing is sent automatically. A half-written draft is
  kept when a starter is added.
- The public comparison page now also covers developer voice
  platforms (Retell, Vapi, Bland, Sarvam voice) with OraOne voice
  stated as roadmap, and answers the per-answer charging question
  plainly for the free beta.

### HTML security headers (28 December 2026)

- First-party HTML responses now carry the content-security policy,
  clickjacking, sniffing, referrer, opener and permissions headers from
  the web server itself, matching the edge proxy policy, so a preview or
  direct deployment is never served without them. HSTS is set over HTTPS.
- Deploys force-recreate the edge proxy so it re-reads the Caddyfile
  instead of serving a stale in-memory config, auth pages describe
  themselves in their meta descriptions, and a multi-size
  `favicon.ico` is served.
- Auth cookie deletion now repeats the HttpOnly, Secure and SameSite
  attributes of the cookies it clears, and the API HSTS header no longer
  claims preload, matching the edge proxy.

### Row-level security enforcing in production (27 December 2026)

- Production cutover completed: backend and workers now connect as the
  non-owner `oraone_app` role (`APP_DB_PASSWORD`), so FORCE row-level
  security policies enforce tenant isolation in the database as a second
  line of defence behind application scoping. Migrations stay on the
  owner role. `docker-compose.prod.yml` encodes the app role so a future
  deploy cannot silently revert to the superuser connection.
- Backups now dump privileges and the restore drill pre-creates the
  `oraone_app` role, so the app role's grants survive a restore.

### Codebase clean-up (28 December 2026)

- The sign-up page meta description now describes creating an account
  instead of saying "Sign in to OraOne", and the sitemap `lastmod`
  reflects the updated public content.
- Dead code removed across the frontend: 64 unused imports/bindings,
  eight unused exported components/constants, and the unused
  `recharts` and direct `@tanstack/router-plugin` dependencies (the
  chart is hand-drawn SVG; the plugin arrives transitively).
  `noUnusedLocals`/`noUnusedParameters` are now enabled so unused
  bindings cannot creep back.

### Deploy and RLS cutover hardening (25 December 2026)

- The production deploy now binds the release archive to the exact
  CI-verified commit: the workflow asserts the checkout is that SHA,
  archives that commit, and the host verifies the archive SHA-256
  before extracting anything. A missing or mismatched checksum
  refuses the deploy.
- `backend/scripts/rls_cutover_check.py` verifies the row-level
  security role switch read-only and fail-closed (non-owner role,
  no bypass, ENABLE+FORCE policies everywhere, unstamped sessions
  read zero tenant rows) for rehearsal and post-cutover proof.
- Sign-up and sign-in fields are pinned by tests to their visible
  accessible labels (name, email, and each consent checkbox).

### Dependency security (25 December 2026)

- The `pypdf` floor is raised to 7.4.2, which carries the ASCII85
  filter security fix; PDF text extraction is unchanged.

### Row-level security cutover proof (25 December 2026)

- The full backend suite now passes connected as the non-owner
  `oraone_app` role against real PostgreSQL, not only as the owner.
  Subject-keyed auth routes (profile, email change, account
  export/delete) stamp the identity service context, and project
  resolution stamps the tenant pin itself, and the Twilio call
  status callback stamps service context after signature verification,
  so no request path runs
  tenant queries unstamped. Production still connects as the owner
  until the operator sets the `oraone_app` password and switches
  `DATABASE_URL`; row-level security is not yet enforcing in
  production.

### Webhook registration and documentation accuracy (25 December 2026)

- Webhook endpoints must now use a public HTTPS address at registration,
  as the documentation has always promised; plain HTTP is refused so
  signed payloads never travel in plaintext. Unknown event names are
  rejected instead of being silently dropped (a dropped typo could leave
  an empty selection, which means all eleven events).
- The Send test delivery (`ping.test`) now carries its body id in the
  `X-OraOne-Delivery` header, like real deliveries.
- An auto-disabled webhook endpoint can be resumed from the studio again.
- Documentation corrected where it understated or misstated behaviour:
  retry rounds and waits, the `ping.test` type, empty-selection and
  auto-disable rules, the architecture event list, and the row-level
  security rollback warning. The GitHub Pages preview no longer carries
  a production-domain CNAME file.

### Audit fixes: risk register, RLS docs, sign-up checkboxes (25 December 2026)

- The Pillow CVE-2026-137940 risk-register entry is reconciled with
  the advisory: Medium (CVSS v4.0 5.7), `ImageMath` crash only, fix
  named as 13.1.0 but not yet published on PyPI; still pending owner
  approval, re-evaluate by 2027-01-24. The docs index no longer calls
  pending items "accepted".
- Row-level-security docs no longer describe `document_chunks`
  NULL-organization rows as awaiting backfill (migration 0088 did
  that) and name the installed stages precisely; RLS remains inert
  until the `oraone_app` role cutover.
- Sign-up legal checkboxes align to the first line of their labels
  with consistent spacing when a label wraps, instead of centring
  against the whole wrapped label.

### All eleven webhook events now fire (24 December 2026)

- Subscribed webhook endpoints now receive every event in the catalogue,
  queued in the same transaction as the change it describes and carrying
  ids, source, status and counts only — no contact details or message
  text: `lead.generated` when a new lead is captured (chat, widget,
  omnichannel or manual entry; bulk contact imports do not fire per row),
  `conversation.finished` when a conversation is closed,
  `document.uploaded` for new documents and new versions (including
  website and text sources), `document.processed` when processing
  completes, `workflow.finished` when a run completes, fails or is
  cancelled, `website.crawled` when a crawl completes, `widget.installed`
  when a widget is published, `widget.escalation` on a new human handoff,
  and `integration.synced` when a sync completes — alongside the existing
  `conversation.created` and `message.created`. Each fires once, on the
  state transition.
- The public webhooks guide now lists all eleven events, documents the
  `X-OraOne-Event`, `X-OraOne-Delivery` and `X-OraOne-Signature` headers
  with signature verification steps, and describes delivery retries
  accurately (up to five rounds with growing delays, at-least-once).
  Product documentation no longer says only two events are emitted, and
  the studio integration guide's signature description now matches the
  actual signing scheme.
- The pricing updates band now states plainly that no launch date has
  been announced.
- Tests now pin the sitemap to the route manifest exactly (no stale or
  duplicate entries, canonical domain only) and check robots.txt against
  the private areas.

### Detailed-review fixes (24 December 2026)

- Knowledge chunks now always carry their organization: existing rows
  were backfilled from their document or website page and the column
  is required, so tenant isolation can never hide a chunk from its
  own business.
- Production deploys now verify the server against a pinned host key
  and refuse to run if CI has not passed for the exact commit being
  deployed.

### Webhook outbox drills (24 December 2026)

- Webhook delivery hardening: dead-lettered rows are now terminal-stamped
  on every failure path, overlapping deliveries of the same outbox row in
  one process no longer double-send, and stale-row reclaim is row-locked so
  two pollers cannot double-count an attempt. Restart recovery, backoff,
  dead-letter, send-once, signature, timeout, and non-2xx behaviour are
  covered by database-free drill tests.

### Booking requests studio screen and double-booking guard (24 December 2026)

- Studio gains a Booking requests screen under Customers: requested,
  confirmed, declined and cancelled tabs with real counts, visitor
  contact, service, preferred or booked time and notes. Confirm,
  decline, cancel and reopen each ask first in plain language; a
  request is never shown as confirmed until the team confirms it.
- Confirming a booking that would double-book an already confirmed
  time now stops with a plain explanation and only goes ahead if the
  owner explicitly chooses to confirm anyway.
- Visitors can cancel their own still-requested booking from the
  website chat; the team is emailed, and a confirmed booking honestly
  asks the visitor to contact the business instead.
- Search descriptions, llms.txt and product docs no longer carry stale
  wording the pages had already fixed.

### SEO exactness (24 December 2026)

- The signed-in studio now serves a private `noindex` head with a neutral
  title and description instead of inheriting the homepage metadata, and
  public structured data no longer appears on sign-in, studio, sample
  workspace, admin or not-found pages.
- Every public page has an exact, unique search title; nested pages carry
  their parent level in breadcrumb structured data with short crumb names.
- The platform and all-solutions pages are linked from the footer, so no
  sitemap page is orphaned from site navigation.
- Photo width/height attributes now match the intrinsic file dimensions,
  and the web app manifest no longer claims maskable icon artwork.

### Premium wording and pricing updates capture (24 December 2026)

- Pricing "Notify me" now captures the address through the newsletter
  double opt-in (`POST /api/newsletter`, with the same Turnstile check as
  the contact form) instead of opening the visitor's email app. The page
  says plainly that a confirmation link must be opened within 48 hours
  before the address is subscribed, shows sending/success/error states,
  and keeps the direct email fallback on failure. The privacy notice now
  covers contact-form messages and the updates list.
- "Early Access" is gone everywhere — public pages, the sample workspace,
  studio billing and admin now say "free beta" consistently, sign-up is
  never described as access by request, and the admin beta screen is
  labelled "Beta Feature Flags" (there is no approval queue). The header
  action is "Sign in" everywhere.
- Removed invented or absolute claims: assistants answer from documents
  (not "trained on" them), no setup-time or "most owners" claims, no
  plan-decided models/branding while billing is off, no invented plan
  limits in the sample billing screen, and booking requests are listed
  as available with team confirmation. The public changelog page now
  states the free-beta status instead of "no public releases yet".
- Sample workspace keeps its one banner and truthful labels with less
  repeated "sample" wording per row; studio empty/error copy drops
  internal process detail. Shared buttons get a stronger focus ring,
  FAQ rows get hover feedback, and skeletons/spinners respect
  reduced-motion preferences.

### Key-route layout and touch targets (24 December 2026)

- Retention customer-group tabs (All customers, Gone quiet, Repeat,
  Recent) now wrap as readable pills instead of crushing into an
  eight-column grid on phones.
- Buttons, header and footer links, growth page tabs and sign-up consent
  rows keep a 44px touch target on phone and tablet widths; desktop keeps
  its denser controls. Switches keep their compact pill with a padded
  44px hit area.
- The inbox assignee picker no longer shows "Loading team members…"
  forever when the team list is empty.
- A populated key-routes Playwright suite now checks public, auth and
  Studio screens (retention/marketing, leads follow-ups, analytics daily
  report, inbox thread) at 390, 768 and 1280 widths for horizontal
  overflow, overlapping tabs, small touch targets and console errors.

### Retention & Loyalty (24 December 2026)

- Retention & Loyalty now shows the customers to bring back, built from
  the leads, conversations and booking requests already recorded: all,
  gone-quiet (60+ days), repeat and recent groups with counts, last
  activity, visit count and a plain-language suggested next step.
  Customers who asked not to be contacted are flagged and never given a
  reach-out suggestion, and nobody is messaged from the list.
- The loyalty stamp card preview fills from a real repeat customer's
  recorded visits, quick actions open a reviewable campaign preset
  (repeat visit, review, referral), and WhatsApp reminders stay marked
  coming soon.

### Booking requests (23 December 2026)

- Visitors on a published widget can now request a booking (service,
  preferred date/time, contact details) through
  `POST /api/widget/booking-request`. The request is stored as
  "requested" for the business's project — it is never shown as confirmed
  until the team confirms it through `GET`/`PATCH /api/booking-requests`.
  Repeat submissions of the same request return the existing one instead
  of creating duplicates.
- Owners and admins are now emailed when a booking request arrives, and
  the other owners/admins are emailed when a request is confirmed,
  declined, cancelled or reopened. Alerts go out after the request is
  saved, once per address per event; repeat submissions and same-status
  retries send nothing, and a mail failure never blocks the booking.

### Lead follow-ups and daily report email (23 December 2026)

- Leads now has an All leads / Follow-ups due view with a due-count badge,
  most-urgent-first ordering from the follow-ups queue, and a per-lead
  "Call now" / "Follow-up due" / "Follow up by" chip. The list only shows
  who to contact; it never messages anyone.
- Analytics now has the daily report email setting for owners and admins:
  on/off toggle and timezone, saved through the API, with an honest note
  when email delivery is not configured yet. An incomplete setting
  response now shows a load error instead of crashing the page.

### Studio inbox three-pane and admin support reply (24 December 2026)

- A conversation now opens in a three-pane desktop layout: recent
  conversations on the left (current one marked), the thread and reply box
  in the middle, and details, assignment and actions on the right. Phone
  and tablet keep the stacked layout with the same routes.
- The Front Desk Inbox list gains a desktop summary rail with real counts
  (needs reply, lead captured, completed), the conversation waiting
  longest, and a by-channel breakdown from the loaded list.
- Admin support inbox rows keep the mailto reply and add a Copy email
  button with a copied confirmation, so replying no longer depends on a
  configured mail client alone.

### Public home truth-copy and FAQ pass (24 December 2026)

- Home hero headline and cards no longer make absolute claims ("never
  miss", "every lead", "instantly"); the sample inbox now shows booking
  requests awaiting confirmation, matching how the assistant works.
- Home FAQ deepened: what the free beta includes, unknown answers,
  documents/customer data, and pausing or removing the chat.
- Hero photo is preloaded; unused legacy hero styles removed.

### Approved design, exact pass (23 December 2026)

- Public site: pricing now uses the approved Starter / Growth / Pro cards
  (free during beta, no invented prices) with an honest email notify band;
  hero, tablet layout, compact side-by-side buttons, footer and image
  placeholders match the approved design; gradients and glass removed.
- Sign-in, sign-up and onboarding use the approved photo-and-card frame
  with Indian business photos, one 72px header, skeleton loaders and
  honest retry states instead of stuck disabled buttons.
- Studio and sample workspace: one sample banner only, deep-teal sidebar
  with readable contrast, 44px touch targets, and WhatsApp, Instagram
  and voice labelled "Coming soon" everywhere until they are connected.

### Studio dashboard and inbox polish (23 December 2026)

- The Studio home now opens with the approved design's stat row (new
  enquiries, leads captured, needs your reply, website chats), latest
  conversations, and weekly enquiry bars counted from real conversations;
  a failed read shows a dash instead of a made-up number.
- The inbox is now the Front Desk Inbox with All / Needs reply / Lead
  captured / Completed filter chips, and the plain-language screen guide
  collapses behind "About this screen" so each screen's own content comes
  first. The phone header fits on one row, coming-soon channel pages link
  straight to website chat, and a partial deploy record no longer crashes
  the website-chat setup or getting-started screens.

### Admin, settings and system states polish (23 December 2026)

- Admin console, account/business settings, team and billing pages now use
  the approved design's names and subtitles (Admin Overview, Organisations,
  Support Queue, Billing Overview, Hours & Holidays, API Keys and similar),
  with channel status shown honestly: website chat live, WhatsApp and voice
  calls coming soon, billing off during Early Access with plans by features
  only.
- Fixed the signed-in sidebar rendering white with washed-out text instead
  of deep teal, a 4px horizontal overflow on settings pages, and settings
  cards whose text touched the card edges.
- Breadcrumb and admin footer text now meet AA contrast on the canvas
  background.

### Public site fixes (23 December 2026)

- Product page hero buttons no longer stretch into tall blocks on phones;
  they sit side by side like the home page.
- Documentation pages now say website AI Chat is live in free beta, with
  WhatsApp, voice calls and Telugu coming soon.

### Lead follow-up queue (23 December 2026)

- Leads now carry a next-action state: who to contact next and by when.
  Hot new leads are due within 4 hours, qualified leads within 24 hours,
  and staff can set or clear their own follow-up time on any lead. The
  new `GET /api/leads/follow-ups` endpoint returns open, contactable
  leads most-urgent first; it only reports the queue and never messages
  a customer.
- Lead scoring now recognises buying intent in Tenglish, Hinglish,
  Telugu and Hindi, not only English, and a reachable phone number plus
  clear buying intent counts as hot.

### New look across the whole product (23 December 2026)

- The approved deep-teal and marigold design now covers every surface:
  public site, sign-in and onboarding, the studio (dashboard, inbox,
  leads, channels, growth and settings), the sample workspace and the
  admin console. Signed-in areas get a deep-teal sidebar with a marigold
  marker on the current section, a warm off-white canvas and white cards.
- New OraOne mark everywhere — a teal ring with a marigold dot — in the
  header, studio, favicon and link-share image. The website widget now
  defaults to the same teal; colours a business already saved are kept.
- Behind the scenes, the account, widget and newsletter hardening below
  ships with this release: sessions end immediately on sign-out, widget
  leads and escalations no longer duplicate, conversation share links
  expire after 30 days, and newsletter sign-up is confirmed by email.

### Account, widget and newsletter hardening (23 December 2026)

- Signing out now ends access immediately: revoked sessions stop working
  straight away instead of remaining valid until the access token expires,
  and signing out everywhere reliably reaches every session, including
  sessions created at the same moment.
- Changing the account email no longer reveals whether an address is
  already registered; the response is the same either way, and
  email-change requests have their own strict rate limit.
- Rate limits now count each signed-in user separately even on a shared
  connection, and forwarded client addresses are checked hop by hop so
  they cannot be spoofed to dodge a limit.
- Widget visitors who leave contact details or ask for a person without
  chatting first no longer create duplicate leads or escalations on
  repeat submissions. Widget visitor sessions expire after 30 idle days
  by default, and the per-widget daily message cap behaves exactly as
  configured (0 blocks, -1 disables).
- Newsletter sign-up is double opt-in: subscribers confirm from an emailed
  link (valid 48 hours, single use) before they count as subscribed, and
  every confirmation email carries an unsubscribe link. When mail delivery
  is not configured the sign-up says so instead of claiming success.
  Repeat sign-ups for an address with a confirmation email sent in the
  last hour send no further email and do not invalidate the link already
  delivered, so the form cannot be used to bomb an inbox.
- Background worker shutdown always completes its cleanup even if one
  worker loop has stopped, and continuous integration now validates the
  deployment configuration files and scripts on every change.
- Conversation share links now expire 30 days after they are created by
  default (`CONVERSATION_SHARE_TTL_DAYS`, clamped to 1-365). Expired
  links return a clear expired response instead of the transcript;
  sharing again mints a fresh link. Links shared before this change get
  the same lifetime measured from when they were shared.
- Widget lead and escalation dedupe is now enforced by the database:
  simultaneous repeat submissions from one visitor produce one lead and
  one escalation, enriched in place, with a single owner notification.

### Stitch UI — foundation and public site (23 December 2026)

- Applied the approved Stitch design to the public site: deep teal
  `#0F5C54` / marigold / off-white canvas tokens (`docs/stitch-ui-tokens.md`),
  O-ring logo, photo-led landing (hero, local-business cards, three steps,
  sample inbox), flat Product / Use cases / How it works / Pricing / Login
  header, and a Stitch-layout pricing page with honest free-beta wording
  ("Get started — free beta", price announced at launch, no invented tiers).
  Website chat live today; WhatsApp, voice calls and Telugu marked
  "Coming soon".

### Daily results report (23 December 2026)

- New `GET /api/analytics/daily-report`: one day's conversations, answers
  sent, qualified conversations, leads captured and questions needing a
  person, compared with the previous day in the owner's timezone
  (Asia/Kolkata by default). Counts only — no visitor names, contact
  details or message text — with a one-line plain-language summary.
- Opt-in daily report email: owners/admins can turn it on with
  `PUT /api/analytics/daily-report/settings` (off by default); the worker
  then emails yesterday's report to active owners/admins at 08:00 in the
  chosen timezone, once per address, with retries for failed sends.
- Hardening: future or implausible report dates are rejected with a clear
  error instead of a misleading empty report; suspended or deleted accounts
  no longer receive owner notification emails (lead alerts, escalations,
  daily report); one organization's email failure no longer blocks other
  organizations' daily reports; report settings now say whether mail
  delivery is configured.
- Public-input hardening: malformed (non-ASCII) webhook/unsubscribe
  signatures now fail closed instead of erroring; widget lead, escalate,
  feedback, event and chat-context payloads and the contact form are
  length-bounded to their stored columns, so oversized unauthenticated
  input is rejected cleanly. The manual production deploy workflow now
  passes the commit SHA its host script requires.
- Documentation status reconciled with the live free beta at oraone.in:
  stale "no production server" wording removed across README, support,
  security, roadmap, portfolio and deployment docs; WhatsApp, voice calls
  and Instagram stay roadmap and Telugu stays experimental in the beta.

### Compact Indian redesign (22 December 2026)

- Premium Indian store hero on home page; updated home visual baselines. Free beta remains live at oraone.in.
- Compact mobile type, buttons and spacing; Indian business photography; less sample text.

### Selected UI (22 December 2026)

- Applied the selected white / ink / indigo homepage, dashboard, mobile and pricing design across public, auth, sample workspace and studio surfaces: spacing, type, cards, sidebar, bottom navigation, fade/rise motion and floating lead card. Honest free-beta and roadmap wording is unchanged.
- Tightened dashboard, sample workspace and studio spacing density (page
  headers, section rhythm, cards, sidebar rows) in the app components only,
  keeping 44px touch targets on small screens.

### Wedge positioning and SEO (21 December 2026)

- Positioning sharpened to the wedge — AI front desk for Indian small
  businesses and startups — across the home hero, use cases (clinic,
  plumbing services, fitness studio, shop, CA/law practice, real estate),
  page titles/descriptions, README, manifest and `llms.txt`. The honest
  status is unchanged: website chat today, WhatsApp/voice/Telugu roadmap,
  free beta with no paid pricing announced.
- `llms.txt` no longer says sign-up is closed or access is by request; it
  offers free sign-up with an email code, matching the site.
- Structured data now includes a `SoftwareApplication` entry (free-beta
  offer, no ratings claimed), organisation area/language, and breadcrumb
  data on public pages. The sitemap carries a content-updated `lastmod`
  from a single constant instead of build time.
- New `/compare` page: honest comparison with AI helpdesk, live-chat,
  agent-builder, WhatsApp-first and enterprise conversational tools,
  including where competitors are the better fit today, a switching
  checklist, comparison FAQs and FAQ structured data.

### Wording consistency: free sign-up and retention (21 December 2026)

- Public wording no longer describes access as "by request" anywhere:
  the status label, home FAQ, product and company pages and page
  descriptions now offer free sign-up with an email code, matching the
  open sign-up. README, decisions record and portfolio say the same, with
  a dated superseding entry in `docs/DECISIONS.md`.
- The privacy notice now states the retention periods the code enforces
  instead of leaving them unconfirmed: account content while the account
  is active, sign-in codes expire after five minutes, error and security
  records are deleted after 30 days, encrypted backups rotate at the
  newest 14 daily and 5 pre-deploy copies, and signup-consent and audit
  records are retained without name or email after account deletion.
- A regression test (`src/test/signup-wording.test.ts`) guards both.

### Sign-up open with Resend email codes (21 December 2026)

- Legal pages are published (version 2026-12-21): privacy, terms, cookie
  notice, acceptable use and refund policy state retention, processors
  (Resend for email, OpenRouter for AI answers), grievance contact and
  governing law in plain language, and are indexable.
- Sign-up is open in the application: name, email, Terms/Privacy
  acceptance and an optional marketing consent, then a one-time code
  emailed through Resend creates the account and records consent
  versions. Public calls to action now offer free sign-up.
- Production startup fails closed without a Resend key sending from the
  verified oraone.in domain and without published legal versions; SMTP
  is a development/CI fallback only. Customer accounts go live when the
  backend is deployed; the static preview has no backend.

### Visual regression gate (21 December 2026)

- The screenshot gate now covers the tablet width (768) as well as phone
  (390) and desktop (1280) for the home, sign-in and sample dashboard
  layouts. All baselines were recaptured, so the per-test pixel
  tolerances that covered stale wording are removed and the comparison
  is exact again. A screenshot-only stylesheet suppresses only the
  route heading's focus outline, whose timing made captures flaky;
  interactive elements keep their outlines so a missing focus indicator
  cannot pass unseen, and a keyboard Tab test in the accessibility
  suite proves a visible indicator on header navigation and on the
  sign-in form's email field and submit button.

### Backend isolation and egress hardening (21 December 2026)

- Idempotency keys are scoped to the project, transient failures and
  one-time credential responses are never cached, and the in-progress
  lock is owner-held with heartbeat for slow mutations.
- Unverified widget contact details can no longer claim or merge another
  visitor's profile or memory; only provider-asserted identity can.
- Webhook endpoints can only be managed from their own project.
- Crawler robots.txt uses the pinned SSRF-safe fetch, site credentials
  are stripped on cross-origin redirects, sitemap discovery stays in
  scope, and CGNAT addresses are not treated as public.
- Validation errors no longer echo submitted input, and AI provider
  errors no longer leak vendor text to clients.

### Accessibility (21 December 2026)

- Client-side navigation now moves keyboard and screen-reader focus to
  the new page heading and announces the new page title.
- The dashboard conversation chart includes a screen-reader data table
  with the same daily values the chart draws.

### Sample workspace and preview honesty (21 December 2026)

- The demo assistant and workspace parent routes now open a real screen
  instead of a blank shell, and the demo assistant pages show the sample
  support assistant instead of "Assistant not found".
- The empty preview workspace keeps its preview banner and identity; it no
  longer looks like a signed-in account. Settings, account and workspace
  pages each show their own honest preview section instead of one generic
  form, and third-party integrations are labelled planned, not available.
- Telugu wording is consistent everywhere: experimental in the signed-in
  beta, not released. The public mobile menu has one close button, and
  workspace menus use disclosure semantics.
- The static preview prerenders every known non-dynamic route, so deep
  links to legal, sign-in and sample pages return their own page instead
  of the homepage with a 404.

### Wording, search metadata and documentation fixes (21 December 2026)

- Private pages (signed-in, admin, auth and onboarding areas) now carry one
  neutral description, "Sign in to OraOne.", with no canonical or `og:url`;
  the root head no longer supplies a homepage `og:url` for them to inherit.
  The 404 page has its own "Page not found" title and `noindex`. Head titles
  for About, Sample demo, Platform, Solutions and Help centre now match each
  page's heading, the document language is `en-IN`, and the short search
  descriptions for Security, Status, Help centre, Changelog and Webhooks are
  fuller. The route manifest keeps only path, title and family per route.
- `llms.txt` lists all 27 sitemap pages; `security.txt` expires within a
  year with `en-IN` and a policy link; the web app manifest uses the white
  theme colour, an `id` and `en-IN`.
- Documentation: the feature matrix is bannered as superseded for status and
  linked from the documentation map with the other previously unlinked
  documents; troubleshooting and configuration now state Resend-primary
  sign-in mail with SMTP fallback; a broken sentence in the configuration
  reference is fixed; stale security/threat-model/decisions paths are
  corrected; the ten-minute setup claim is removed; model and plan wording
  states that billing is off and no paid plans are offered in the free beta;
  and the full document upload file types are listed.

### Home page punctuation (21 December 2026)

- Use-case cards on the home page no longer show a doubled full stop
  after the problem sentence, and a rendered-page test guards the copy.

### Studio loading states and effect cleanup (21 December 2026)

- The assistant install screen now shows its load error (or asks for a
  workspace first) instead of staying on the loading screen when loading
  fails or no workspace is selected.
- Switching assistants, campaigns, workflows or runs no longer keeps the
  previous item's details, test conversation or notices on screen while
  the next one loads, and refreshing the same item no longer blanks it.
- Knowledge polling drops late responses for a folder that is no longer
  on screen, so a slow poll cannot overwrite the current folder.
- All 29 React Hooks compiler warnings (synchronous state updates in
  effects and a ref written during render) are fixed at the source and
  both rules are back to errors, so the patterns cannot return silently.

### Sign-in redirect hardening and library test coverage (21 December 2026)

- The post-sign-in redirect check now resolves the requested destination
  the way a browser would and accepts same-site paths only. Backslash and
  control-character forms that browsers treat as links to another site
  (for example `/\host`) previously passed the prefix check and now fall
  back to the Studio home.
- Added unit tests for the workflow status labels, platform analytics
  helpers, session device labelling and the server error capture/page
  helpers, which previously had no direct coverage.
- Studio product areas with a working screen read "Available today"
  again: the public-site "In free beta — by request" label describes how
  a visitor gets access and does not belong inside a signed-in account.
  This also repairs the Studio OS unit test the label change had broken.

### Status figures reconciled (21 December 2026)

- README and product-portfolio status wording reconciled; paused gates
  (legal approval, provider activation, production deployment) are tracked
  separately from internal completion.

### Public pages prerendered with page-specific metadata (21 December 2026)

- The GitHub Pages preview now prerenders every static route to its own
  HTML file instead of serving the homepage shell with a 404 status for
  deep links, so each public page carries its own title, description,
  canonical and social-preview tags before any JavaScript runs.
- Every indexable page has a unique, honest search/social description
  (previously one templated sentence, and four public pages were described
  as a "workspace preview"); the homepage tagline is one shared constant
  across the root head, home route and content.
- Added `llms.txt`, `.well-known/security.txt` and a web app manifest;
  robots.txt now disallows the bare private roots (`/app`, `/studio`, …)
  as well as their subpaths; solution photos carry descriptive alt text
  and correct dimensions.

### Review fixes: preview caveat, derived metrics, punctuation test (21 December 2026)

- The public documentation (`/docs` and the quick start) now states that
  sign-up is closed until legal approval and access is by request, so the
  setup steps are not read as a live account flow.
- Sample qualified leads (326), leads sent to CRM (48), appointments (94)
  and appointments via chat (77) are now sums of the daily sample records,
  covered by tests, instead of separate constants.
- The punctuation regression test also covers the `problem` copy field.

- Documentation now states consistently that oraone.in is a static frontend
  preview on GitHub Pages for review only, with no production backend, no
  live customer accounts and sign-up closed; it is not a production
  deployment.
- Remaining sample counts (navigation badges, notifications, assistants,
  knowledge sources and dashboard attention items) are derived from the
  central sample records and labelled as sample data, fixing the onboarding
  assistant source count disagreement.
- A punctuation regression test checks public prose and the preview caveat
  for terminal punctuation, doubled punctuation and stray spaces before
  punctuation.

### Sample figures derived, status wording aligned (20 December 2026)

- Sample workspace totals, rates and attention counts are now derived from
  one sample daily-activity seed and the loaded sample records, so the
  dashboard, inbox and analytics agree (the daily rows previously summed
  to 9,798 answered while the cards said 9,788; the seed now sums to the
  displayed 9,788, i.e. 78.4%). Chart and analytics labels show the
  last seven days relative to today instead of a fixed October week, and
  public pages revised in December no longer say "October 2026".
- README and product portfolio now state the same internal ~84% / overall
  ~78% estimates with the same definitions, and describe legal approval,
  provider activation and production deployment as owner-paused gates, not
  current blockers. Sign-up stays closed and those channels stay labelled
  roadmap until each gate is done.
- Operations evidence wording corrected: the October RBAC verification and
  backup/migration rehearsals are labelled historical (current migration
  head is `0081_rls_force`), and monitoring hooks are stated as unproven
  until test-fired on a real host.

### RLS FORCE: owner subject to tenant policies (20 December 2026)

- Migration `0081_rls_force` recreates every `tenant_isolation*`
  policy `TO PUBLIC` (command/`USING`/`WITH CHECK` preserved exactly)
  and sets `FORCE ROW LEVEL SECURITY` on every policy table, so a
  non-superuser table-owner connection fails closed instead of
  bypassing tenant isolation. Alembic stamps the explicit service
  context for its own connection so data migrations keep working.
  Static pins plus a live-PostgreSQL owner proof (zero rows
  unstamped, pinned tenant only, wrong-tenant write rejected) run in
  CI. RLS remains inert until the `oraone_app` role cutover.

### RLS stamps: workers, inbound webhooks, identity (20 December 2026)

- Every background own-session site now opens through a reason-logged
  `service_session` stamp (worker loops, workflow scheduler/runner,
  webhook outbox, document processing, sync, crawler, lead
  notification); jobs that resolve one tenant re-pin that organization
  before tenant work. A static test fails on any new unstamped
  own-session site.
- Inbound omnichannel/voice webhooks resolve their binding in scoped
  service context and stamp the binding's organization after
  authentication; the Stripe webhook stamps service context after
  signature verification. Identity bootstrap and invite
  preview/acceptance stamp explicitly, failing closed (503) when the
  stamp cannot be applied. RLS remains inert until the role cutover.

### RLS cutover prep: context stamps, live proof, workflow pins (20 December 2026)

- RLS context plumbing gains a user-only shape (pre-tenant identity
  paths) and `scoped_rls_context` (stamp for a block, restore the
  previous pin — a scoped service stamp cannot leak bypass).
  Platform-context and platform-admin resolution now stamp service
  context for the pre-tenant user lookup (the admin lookup previously
  ran unstamped and would have 403'd every admin at cutover), then
  downgrade to user-only or re-stamp service once the platform role
  authorises cross-tenant access. Public contact/newsletter handlers
  and error-event persistence stamp reason-logged service context.
  Catalogue seeding (plans/products) and feature-flag resolution
  (cohort overrides) stamp scoped service context and restore the
  caller's tenant pin. Public widget and API-key resolution stamp a
  scoped service context for the key lookup only, then pin the
  resolved organization (API keys only after secret/expiry verify);
  unknown or unverified keys leave no context and a stamp failure is
  HTTP 503. Remaining unstamped paths (workers, inbound webhooks,
  identity bootstrap / org creation / invite acceptance) are listed
  in `docs/security/ROW-LEVEL-SECURITY.md`; still inert until the
  `oraone_app` role switch.
- `backend/tests/test_rls_live_pg.py` proves the policies bite against
  real PostgreSQL in CI (`SET LOCAL ROLE oraone_app`): unstamped reads
  zero tenant rows, wrong-tenant writes fail `WITH CHECK`, user-only
  sees only its identity row, service sees both tenants, pin survives
  commit. Skips where Postgres is unreachable.
- Every GitHub Actions workflow is now pinned to full commit SHAs
  (`pages-preview.yml` was the last tag-pinned one) with
  `persist-credentials: false` on its checkout.
- `studio-more.tsx` split into six sibling modules behind a barrel;
  `studio.tsx` frame/navigation split into `studio-frame.tsx`
  (re-exported, no route or behaviour change);
  eslint-plugin-react-hooks 7.1.1 (fixes its eslint 10 peer range;
  two React Compiler rules held at warn for the effect-driven data
  loads). TypeScript 7 remains blocked by typescript-eslint's
  `<6.1.0` peer range.
- Signed-in UI honesty fixes: admin "Customer workspace" links to
  `/studio` (not the sample `/app`), organisation roles list corrected,
  marketplace install no longer claims success without a returned
  assistant/workflow, webhook secret rotation requires confirmation,
  API-keys/analytics clear stale data on workspace/period switch.

### Row-level security stage 3 prep (20 December 2026)

- Migration `0080_rls_stage3_global` installs fail-closed policies
  (`ENABLE`, not `FORCE`, `TO oraone_app`) on the nine global/platform
  tables stage 2 left undecided, so every ORM table now carries a
  policy: `plans`/`products` readable by stamped sessions but
  service-write-only; admin config, `error_events`,
  `contact_submissions` and `newsletter_subscribers` service-only
  (no public-insert policy — the newsletter upsert needs UPDATE on
  conflict, so the public handlers stamp service context at cutover);
  `feature_flag_overrides` readable only for the pinned tenant's
  organisation-scope rows, cohort rows and writes service-only.
  Still inert while the app connects as owner/superuser; the cutover
  (context stamping on the remaining paths, role switch) is unchanged
  as a deployment gate. Plan and rollback:
  `docs/security/ROW-LEVEL-SECURITY.md`.

### Row-level security stage 2 (19 December 2026)

- Migration `0079_rls_stage2` extends fail-closed `tenant_isolation`
  policies (`ENABLE`, not `FORCE`, `TO oraone_app`) to the remaining
  64 tenant-scoped tables: 49 direct `organization_id` tables,
  nullable-org log/history tables (NULL-org rows service-only;
  `feature_flags` global rows readable by a stamped session but never
  tenant-writable), join-based policies for org-less child tables
  (`messages`, `agent_configs`, `crawl_logs`, `team_members`,
  `widget_domains`), and identity tables scoped to the pinned
  user/org. Org resolution now stamps an explicit service context for
  the pre-tenant identity lookup, then the tenant context. Still
  inert while the app connects as owner/superuser; nine
  global/platform tables remain for a cutover-stage policy decision.
  Plan and rollback: `docs/security/ROW-LEVEL-SECURITY.md`.

### Row-level security stage 0+1 (19 December 2026)

- Tenant-context stamping is now fail-closed and survives mid-request
  commits: `backend/app/database/rls.py` pins `app.org_id` /
  `app.user_id` / `app.bypass_rls`, re-stamps after every commit via an
  `after_begin` listener, and raises instead of logging-and-continuing
  (org and platform-admin dependencies return HTTP 503). Platform
  admins stamp an explicit, reason-logged service-bypass context.
- Migration `0078_rls_stage01` creates the non-owner, `NOBYPASSRLS`,
  `NOLOGIN` `oraone_app` role and fail-closed `tenant_isolation`
  policies (`ENABLE`, not `FORCE`) on 14 core tenant tables. Inert
  while the app still connects as the owner/superuser role — no runtime
  behaviour change; enforcement starts at the documented cutover.
  Audit, staged plan and rollback: `docs/security/ROW-LEVEL-SECURITY.md`.

### Real-backend journey runnable in CI (19 December 2026)

- The SMTP fallback gained `SMTP_USE_STARTTLS` (default `true`): a plain
  connection is still upgraded with STARTTLS unless explicitly opted out,
  which is what a local Mailpit capture server needs. Previously every
  non-SSL connection was upgraded, so Mailpit could never receive a
  sign-in code.
- Added the deterministic OpenRouter stub
  (`e2e/support/openrouter-stub.mjs`, chat + embeddings, answers verbatim
  from retrieved context) with contract tests, and
  `backend/scripts/seed_e2e_journey.py` for the journey's existing
  passwordless account.
- `e2e/journey.spec.ts` now reads the sign-in code from Mailpit's API,
  shares one signed-in browser session across its steps (per-test contexts
  signed later steps out), and matches the current studio labels.
- `docs/operations/CI-JOURNEY-PACK.md` holds the ready-to-paste CI job
  (Postgres/pgvector, Redis and Mailpit services, stub, seed, journey)
  for the workflow file, which is changed through the GitHub web UI.
- Fixed the inbox for customer conversations: widget/channel threads have
  no staff owner, but inbox reads were owner-scoped, so they never listed
  and 404'd when opened. Staff can now open their own threads plus
  ownerless customer threads in their organization; another member's
  personal thread stays private. Found by running the journey end to end.

### Backend type gate complete, authorization fails closed (19 December 2026)

- Fixed the last 6 mypy errors in `app/services/authorization.py`: when the
  DB session or organization is missing, subscription resolution now reports
  a blocked "unknown" posture, the entitlement snapshot is empty (entitles
  nothing), and the quota policy denies as unavailable — previously a missing
  session could fall through to the default-Free allow path. Three new tests
  pin the fail-closed behaviour.
- CI now runs `mypy app` over the whole backend (325 source files,
  error-free) instead of a clean-packages subset.

### Backend type and coverage gates, phase 2 (19 December 2026)

- Removed all 19 unused `# type: ignore` comments and fixed the feasible
  mypy errors across `app/api` and `app/services` (annotation and guard
  fixes only; no behaviour change intended), taking `mypy app` from 140
  errors in 38 files to 6 errors in `app/services/authorization.py`, where
  an optional session/organization can reach DB-backed policies.
- The CI mypy gate now also covers `app/core`, `app/providers` and
  `app/database` (142 source files, error-free).
- Added a backend coverage ratchet: the CI test step runs with coverage and
  `fail_under = 60` in `backend/pyproject.toml` (measured 64.8% when added;
  the floor only moves up), plus a pull-request diff-cover gate requiring
  80% coverage of changed backend production lines. See
  `docs/guides/TESTING.md`.

### Home use-case photography, hero panel and type scale (19 December 2026)

- Each of the six home use-case cards now has its own industry-matched
  photograph (dental clinic, plumbing, fitness studio, online shop,
  professional practice, letting agency) instead of cycling four generic
  shop photos with repeats; credits in `docs/IMAGE-CREDITS.md`, and a unit
  test pins one unique photo per industry.
- Hero product panel widened (narrower copy column, slimmer panel side
  columns) so the conversation column is no longer squeezed and its labels
  no longer truncate at desktop width; on mobile the panel is compact
  (tighter spacing, draft hint hidden) while keeping the cited answer and
  composer visible.
- One shared type scale (`TYPE` in `src/components/site/layout.ts`) now
  drives headings, leads and body copy across the home page, templates and
  header/footer, replacing one-off arbitrary sizes.
- Removed the last orphan generated images
  (`public/media/generated/solution-*.webp`, unreferenced since solution
  cards moved to photography) and their generator script.

### Backend type-check gate, phase 1 (19 December 2026)

- Added mypy to the backend dev tools with a strictness baseline in
  `backend/pyproject.toml`. CI now type-checks the error-free packages
  (`app/schemas`, `app/middleware`, `app/connectors`, `app/emails`, plus
  everything they import) so they cannot regress; the remaining known
  errors in `app/services` and `app/api` are being fixed package by
  package before the gate covers the whole backend.
- Fixed the eight type errors that gate surfaced in shared modules:
  egress-guard address typing, Redis cache return casts, structlog
  processor typing, and a misplaced ignore in the org-scoped repository.

### Security: vite 8.1.7 (19 December 2026)

- Upgraded vite 8.1.6 → 8.1.7, the fixed release for the critical advisory
  flagged by the CI security job. Production build, typecheck and the
  338-test unit suite pass on the upgraded toolchain.

### Theme-match polish against the selected Theme v3 (white/ink/indigo) design (19 December 2026)

- Landing hero now matches the selected theme proportions: tighter headline,
  wider product panel with the lead-details column visible at desktop width,
  indigo-tinted selected conversation, plain eyebrow (no pill), and the
  secondary action as an underlined text link with arrow.
- Sign-in left panel moved from a lavender wash to the theme's white/muted
  ground; pricing hero and cards tightened (spacing, 12px radius, theme
  shadow, smaller price); Studio sidebar gained the theme's small muted
  icons beside each label, keeping 44px touch targets.
- Mobile 1 bottom navigation (Home, Assistants, Inbox, Leads, More) on
  mobile and tablet for Studio and the sample workspace; desktop keeps the
  sidebar, same theme/icons/font everywhere.
- GitHub Pages frontend preview: `PAGES_PREVIEW=1 bun run build` produces a
  static SPA shell under `/OraOne/` (demo/sample data only, no backend or
  keys) deployed by `.github/workflows/pages-preview.yml` from `develop`.
  Production stays on the VPS from `main`.

### North star: radical simplicity (18 December 2026)

- Recorded in `docs/DECISIONS.md` §0 and the README: every screen must pass
  "can a small non-technical business owner use this in minutes, without
  help?" Studio navigation regrouped around that path (Start here →
  Customers → More channels → Grow → Settings) with plain labels
  ("Your documents", "Needs a person", "Assistants"), the assistants home
  shows the three steps to go live, and editor wording drops jargon
  ("Assistant settings", "Test your assistant").

### Excellence audit fixes: widget lead capture, live replies, fail-closed quotas (18 December 2026)

- The embeddable widget now completes the Product 1 loop for anonymous
  visitors: after the first answer it offers a contact-details form
  (honouring the collect-leads setting, now editable in Studio along with
  suggested questions, offline message, position and the
  "Talk to a person" escalation option), answers show their sources, and
  the open panel polls the transcript so human inbox replies appear live
  instead of only after a page reload.
- Subscription and quota enforcement now defaults **on** outside
  development; a production environment that forgets
  `AUTHZ_ENFORCE_SUBSCRIPTION` / `AUTHZ_ENFORCE_QUOTAS` no longer
  silently gives away usage. Explicit `false` remains the deliberate
  monitored-rollout opt-out.
- One-way doors closed: a lead can be unassigned (explicit null), and an
  assistant's knowledge binding can return to "all active knowledge".
- Provider error details are no longer returned to clients (logged
  server-side, plain message returned); AI-cost usage is shown in dollars
  instead of micro-USD; knowledge upload accepts the spreadsheet /
  presentation / data formats the backend already parses; copy buttons
  report failure instead of failing silently; the sample workspace
  search shortcut (Ctrl/⌘K) now works; hashed assets and `widget.js`
  get explicit cache headers at the edge.

### Backend test suite hermetic and green without Postgres (18 December 2026)

- The long-standing "36 failed + 1 error (Postgres not configured)" local
  baseline was mostly not Postgres: 27 failures were ambient proxy
  environment poisoning. httpx parses `NO_PROXY` at client construction, and
  a bare `::1` entry makes it raise `InvalidURL` before any request, so
  provider-send tests failed on proxied machines while CI stayed green.
  `backend/conftest.py` now clears the proxy variables for every test, the
  same hermetic treatment the mail provider already had.
- The remaining failures were test wiring, not product code: the widget
  daily-cap counter (`reserve_counter`) is now stubbed alongside the AI
  budget reservation; webhook signature-rejection tests override the DB
  dependency with a dummy session (rejection happens before any DB use);
  and one workflow crash-recovery test was missing its Postgres-only skip
  marker.
- Result, verified locally with no Postgres and the proxy environment
  intact: **1726 passed, 105 skipped, 0 failed**. The skipped tests are the
  genuine Postgres-backed ones; CI provides Postgres and runs them.
- Browser tests: two stale assertions fixed against the current UI (admin
  Users live panel disabled in design preview; sample-demo CTA now points
  to `/demo`), each re-run green at 390 px. The `test:e2e:<tag>` scripts
  matched zero tests in the default Playwright config — the tagged legacy
  suites are not in `testMatch` — so the scripts were removed and the
  testing guide, README and development docs now describe the default
  mocked-API suites, the real-backend journey config, and the legacy
  suites' actual status truthfully.

### Internal completion: Studio hub labels, admin support inbox, cleanup (18 December 2026)

- Studio hub cards for Inbox, Marketing, Marketplace, Integrations and Calls
  now read "Available today" (their screens exist) instead of the out-of-date
  "Planned" / "Not connected yet" labels, and the Marketing card opens the
  real `/studio/marketing` screen instead of a disabled "Set up" button.
  "Available today" still does not claim provider setup behind a screen.
- Admin Support page is now a live support inbox: verified platform admins
  can list, search and filter the contact/demo/sales submissions stored by
  `POST /api/contact` (`GET /api/super-admin/contact-submissions`, reads
  audited without submission content). Read-only; replies go from the team
  mailbox and no ticket status is invented.
- Cleanup decisions closed: unused `alert` UI primitive and the unreferenced
  October dashboard screenshot deleted; architecture complete-plan status
  table corrected (contact forms, assignment, internal notes, channel code);
  README/portfolio status restated to ~85% with the closed billing decision
  removed from the external-blocker list.

### Provider activation dry-run check (18 December 2026)

- New operator script `backend/scripts/check_provider_config.py`: a
  no-network, no-spend dry run that reports OpenRouter, Resend/SMTP,
  WhatsApp, Instagram, Twilio, ElevenLabs and Turnstile as configured,
  off, or partially configured, checks value formats and placeholder
  values, and flags shared keys that differ between the root and backend
  production env files. It never prints a setting value, so its output is
  safe to share. Covered by `backend/tests/test_provider_config_check.py`.
  It proves configuration shape only; each provider still needs its live
  test before it can be called live.

### Decisions recorded: free beta, AI caps, licence, Turnstile (18 December 2026)

- New [decisions record](docs/DECISIONS.md) is the durable source for these
  choices; README, configuration and deployment docs now point to it.
- Billing stays a free beta: `ORAONE_FREE_ACCESS_ONLY=true` by default, no
  paid checkout and no published prices until legal approval, a production
  server and a payment provider are all ready. Pricing copy remains honest
  free-beta / request-access wording.
- Free-plan AI caps documented with their verified values: 100 AI
  messages/day, 250,000 tokens/month, and estimated-spend caps of US$1/day
  and US$5/month per organization (`AI_DAILY_USD_CAP` /
  `AI_MONTHLY_USD_CAP`, environment-tunable), with
  `google/gemini-2.5-flash` as the cheap default model. Caps are a hard
  stop with an honest message, reserved before any model call.
- `LICENSE` holder is now named generically as OraOne only (proprietary,
  all rights reserved, viewing/evaluation only, contact founder@oraone.in);
  the previous company-entity name was removed from the LICENSE, README and
  licensing audit because no such entity has been confirmed.
- Cloudflare Turnstile is the chosen CAPTCHA, optional and off unless
  `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY` are configured; without
  keys the existing rate limits and email-code sign-in apply. The Cloudflare
  account and keys are an external owner step.
- Conversation `assigned_to` is documented as workflow routing only: read
  access stays owner-scoped and assignment grants no access.
- Account self-service: email change (new address verified by code before
  it becomes the sign-in identity) and session list/revoke (see your own
  active sessions, revoke a session so its refresh token is rejected).

### Performance and documentation truthfulness (December 2026)

- Frontend assets are now served pre-compressed (gzip/brotli) by the app
  server itself, unused React Query provider removed, home page no longer
  bundles all marketing/docs content, and the three stylesheets ship as
  one file in the same cascade order. Home preloaded assets drop from
  ~782KB to ~728KB raw (~153KB brotli).
- Theme v3 documented as canonical across README and design docs,
  superseding Ink & Amber/Sora references; README status updated with
  external blockers; homepage/status copy states sign-up is closed until
  legal approval; stale media review and Sora font licence removed.

### Studio live-verification fixes (December 2026)

- Studio desktop navigation is now a left sidebar instead of a four-row
  sticky header, so content starts near the top of the viewport.
- Assistant cards show the assistant's real description and status instead
  of collapsing every non-picker description to "Other".
- Knowledge document table fits phone widths (chunk count and upload date
  move out of the small-screen table; the delete action is no longer
  clipped), inbox/leads search fields no longer overlap their controls,
  and the widget embed code wraps instead of clipping on phones.

### Theme v3 — white / ink / indigo (December 2026)

- Complete visual redesign to the selected Stripe-like theme: white ground,
  ink text, indigo primary, hairline borders, Inter everywhere (Sora
  removed). Applied to marketing, pricing, docs, legal, contact, demo,
  auth, onboarding, Studio, admin, the embeddable widget and the sample
  workspace. Logo, favicon and OG image regenerated in indigo.
- Primary call to action is now "Request access" while sign-ups stay
  closed until legal documents are approved; billing remains free/off
  with payments disabled, stated plainly on the billing screen.
- Self-serve account data controls wired into Studio account settings:
  download the account export as JSON (scope and exclusions stated in the
  UI and the file), and delete the account after re-typing the account
  email plus `DELETE`, with backend blockers (workspace with other active
  members, last platform super-admin) shown plainly and the honest
  retention note after deletion. Hard-erasure retention rules remain an
  owner/legal decision.

### Non-UI truthfulness and hardening (December 2026)

- Contact copy routes support/privacy/security questions to the only
  confirmed mailbox, founder@oraone.in (labels kept); sign-in code expiry
  copy corrected to five minutes everywhere; staff inbox replies marked
  available for website chat with the channel-setup caveat for
  WhatsApp/Instagram/email.
- `/docs/integrations` added to the route manifest and sitemap, with a test
  that every indexable file route is listed.
- API docs (Swagger/ReDoc/OpenAPI) are no longer served in production-like
  environments; unpublished widget config is no longer publicly readable;
  the free beta plan gets a real REST API cap (30 requests/minute);
  idempotency keys are scoped by method and body fingerprint (422 on reuse
  with a different body); escalation email and embedding calls no longer
  block the event loop.
- Dead code/dependencies removed (`signed_webhook`, `react-hook-form`;
  `requests`/`httpx2` moved to dev requirements); Caddy CSP drops the unused
  Google Fonts hosts and the unsubmitted HSTS preload claim; production
  compose no longer migrates twice.
- Sign-in, dev-login and refresh responses no longer return access/refresh
  tokens in the JSON body; the session lives only in httpOnly cookies
  (response body is just `token_type`/`expires_in`).
- Stale documentation corrected (cleanup inventory, e2e README, portfolio,
  product guide, roadmap, security and Hostinger guides).
- Knowledge screen: website ingest is now wired to the crawl backend (add a
  page or whole site, real pending/crawling/ready/failed/paused states,
  pause/resume/cancel/recrawl/delete), and document processing plus crawls
  poll automatically until they finish instead of needing a manual refresh.
- Inbox thread: export a conversation as Markdown or JSON and delete it
  (with confirmation), wired to the existing backend endpoints.
  Conversations can now be assigned to a teammate (or unassigned) from the
  thread: `POST /conversations/{id}/assign` is owner-scoped like the rest
  of the conversation surface, the assignee must be an active member of
  the organization, and `assigned_to` is returned in conversation
  list/detail responses. Assignment records follow-up responsibility; it
  does not change who can open the thread.
- Sales page call-to-action copy now matches the "Request access" action
  (it previously said "then sign in" while sign-ups are closed).
- Account data export and deletion backend. The export endpoint returns the
  signed-in caller's account record, recorded signup consents and
  organization/project memberships, with its scope and exclusions stated in
  the payload (secrets and other members' data are never exported). The
  delete endpoint requires re-typing
  the account email plus `DELETE`, is refused while the caller owns a
  workspace with other active members or is the only active platform
  super-admin, then soft-deletes solely-owned workspaces, removes
  memberships, revokes API keys and pending invitations, anonymises the
  user row and revokes every session. Typed frontend API helpers added;
  self-serve UI wiring followed with Theme v3 (above); hard-erasure
  retention rules remain an owner/legal decision.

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
