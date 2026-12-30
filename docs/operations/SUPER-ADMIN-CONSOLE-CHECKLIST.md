# Super Admin Console — 20-section master checklist

Last audited: 2026-12-30. Scope: the platform-admin console at `/admin`
(28 route files, 24 sidebar destinations) and its backend
(`backend/app/api/super_admin/`, `backend/app/services/platform_admin/`,
plus admin analytics/config/logs/beta modules).

Rules that apply to every section:

- Access is verified server-side on every request
  (`get_platform_admin`: platform role `super_admin` or `admin`, re-read
  from PostgreSQL; organization roles never grant platform access). The
  RLS service context is stamped only after that check and fails closed.
- Sensitive reads and all writes are audit-logged. Secrets are masked and
  read-only; plaintext never leaves the server.
- Real data or an honest empty/unknown state only. No mock records, no
  invented statuses, costs, backups or uptime. The dev-only design
  preview is labelled sample data and never calls the API.
- Free beta: billing is off. No payment is collected, no invoice is
  issued to customers, and no price is presented as active.

Percentages are an honest completeness estimate for the section as an
operator tool, not a quality score for the underlying product. Overall
(section 20) is the mean of sections 1–19: **82%** (1552/19 = 81.68,
rounded).

| #   | Section                    |   % | Evidence today                                                                                                                                                                                                                                                 | Main gap                                                                                                                                       | Estimate to close gap                                                          |
| --- | -------------------------- | --: | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| 1   | Health                     |  90 | `/api/health`, `/ready` (Postgres + Redis probes); console-health DB probe with latency, host CPU/RAM/disk when available; background-worker heartbeat (`worker_heartbeats`, migration `0092`, written every 30s by the worker process) reported alive/stale/never-seen with age on Monitoring, Automation and Infrastructure — never operational without a recent heartbeat; Infrastructure page reports probed/configured/unknown instead of hardcoded "operational"; stale-worker evaluation records a firing/resolved `worker_stale` alert in `operational_alerts` (same 90-second staleness threshold as the heartbeat summary; never-seen or unreadable heartbeats fire and resolve nothing), and operator paging POSTs kind/severity/counts/timestamps to `ORAONE_OPERATOR_ALERT_WEBHOOK_URL` on firing/escalation/reminder/resolution with a one-hour cooldown and the outcome recorded on the alert row (migration `0096`); evaluation runs every five minutes in the worker and API processes with one advisory-lock runner per pass, so an API process pages even when the worker itself is dead | No frontend probe, no uptime history; paging reaches nobody until the operator sets the webhook URL and test-fires it | Operator webhook setup + test-fire, then uptime history |
| 2   | Errors (target < 0.5%)     |  95 | Scrubbed `error_events` store, Errors page + log viewer with detail/download; every worker flushes batched counts into persisted hourly buckets (`request_hourly_buckets`, migration `0091`, service-only RLS), so the 5xx rate against the 0.5% target is platform-wide, survives restarts, and shows trailing 24-hour and 7-day windows (no data = "no data yet", never 0%; per-worker counters remain a labelled fallback when buckets are empty/unreadable); external `/api/v1` rate labelled with its scope; breach evaluation over the trailing two hourly buckets (current partial + previous complete hour) with a 100-request volume floor records a firing/resolved `error_rate_breach` alert in `operational_alerts` (migration `0094`, service-only RLS, shared with latency/worker-stale/security-unacknowledged conditions); buckets also aggregate measured response durations (sample count, summed ms, slowest response; migration `0097`), and a `latency_breach` alert (severity medium) fires when the average recorded duration over the same two buckets exceeds the threshold (default 1000ms, at least 100 measured responses, `ORAONE_LATENCY_ALERT_THRESHOLD_MS`, `0` disables) and resolves at or below it — pre-`0097` buckets hold zero samples and decide insufficient data, never a fabricated average, readable at `GET /api/super-admin/alerts` with paging outcome fields; insufficient or unreadable data never resolves a firing alert; operator paging POSTs kind/severity/counts/timestamps to `ORAONE_OPERATOR_ALERT_WEBHOOK_URL` on firing/escalation/reminder/resolution with a one-hour cooldown and the outcome recorded on the alert row (migration `0096`); evaluation runs every five minutes in the worker and API processes with one advisory-lock runner per pass | Average-duration alerting only (no percentile/tail view in the console yet, and samples accumulate only from migration `0097`); a hard process kill can lose at most one unflushed batch per worker (≤50 requests / 10 seconds); paging reaches nobody until the operator sets the webhook URL and test-fires it | Operator webhook setup + test-fire; percentile latency view ~0.5 day |
| 3   | Customers                  |  97 | Organizations list/detail (members, counts, usage), platform users list with search/paging, overview counts, and per-user account controls on the Users page: platform-role change (admin/manager/user under the platform-RBAC policy), suspend with every session revoked, reactivate, and sign out everywhere — all confirmation-gated and audit-logged, idempotent where a state repeat is possible, and refused for the caller's own account, for `super_admin` accounts, and for peer administrators when the caller is an `admin`; a failed session revocation is reported, never claimed; per-user detail (`GET /api/super-admin/users/{id}`, audit-logged, unknown/soft-deleted 404) opened from the Users page shows identity, workspace memberships with stored role/status, plan and subscription status, and recorded usage totals for the workspaces the account is an active member of (usage is per workspace, labelled as such, never per-person activity), with the membership list capped at 100 rows while counts and usage cover every membership | Membership list caps at 100 rows; no per-person activity view (usage is recorded per workspace) | Membership pagination ~0.5 day if a real account needs it |
| 4   | Tickets / support          |  92 | Support inbox lists real contact/demo/sales submissions, searchable, with status/assignee filters and counts by status; ticket workflow (migration `0098`): status new → in_progress → resolved with reopen, assignment to a platform administrator only (fail-closed, auto-assign on start), audit-logged start/resolve/reopen/assign endpoints, idempotent repeats, 409 on invalid moves; console Support page offers the start/resolve (with resolution note)/reopen/assign controls behind confirmation dialogs, shows status/assignee/last-change/resolution note per ticket, reloads server state after every confirmed write, keeps status controls working if the administrator list cannot load, and loads assignee options from the administrator directory endpoint (`GET /api/super-admin/administrators`, platform administrators only, searchable and paged, loaded in full by the console) so every administrator is pickable however many user accounts exist; 7-day counts by type and ticket counts by status in console-health; SLA tracking against stated targets (start work within 24 hours of receipt, resolve within 72 hours, due soon within 4 hours of a deadline) derived server-side from the stored timestamps at one shared moment per response — per-ticket state and deadline in the list and in every ticket write response, counts by SLA state under the search/type filters, and an SLA-state filter; only the current state's clock is measured (a late start is not retained once work begins, and a reopened ticket is measured to its latest resolution, because only the latest status change is stored), and undecidable timestamps report `unknown`, never a guessed verdict | No in-console reply — replying is from the team mailbox; SLA history (late starts, reopen counts) is not retained | In-console reply 1–2 days |
| 5   | Analytics                  |  80 | Platform analytics overview (30-day series), usage totals and top organizations, overview counts                                                                                                                                                               | No cohort/retention or channel funnel view                                                                                                     | 2 days                                                                         |
| 6   | Billing                    |  70 | Subscription/plan records with honest free-beta framing; MRR derived only from subscription records                                                                                                                                                            | No payment provider connected — intentional while billing is off                                                                               | Blocked on paid-launch decision; then 1–2 weeks                                |
| 7   | Invoices                   |  60 | Real invoice rows counted by status on Billing page and console-health; empty state is expected and stated                                                                                                                                                     | No invoice list/detail/document — none are issued in free beta                                                                                 | With billing (above)                                                           |
| 8   | Security                   |  95 | Security events by severity/type/triage status with recent list, acknowledge/resolve workflow (open → acknowledged → resolved, migration `0093`, platform-admin only, audit-logged, idempotent, status filter and badges in the console), audit log, masked secrets inventory, RBAC + RLS enforcement, authz metrics; ageing evaluation records a firing/resolved `security_unacknowledged` alert in `operational_alerts` when high/critical events sit open and unacknowledged over 24 hours (critical severity when an aged critical event is present; acknowledged/resolved and low/medium events never count; counts and capped event ids only, no payloads), and operator paging POSTs kind/severity/counts/timestamps to `ORAONE_OPERATOR_ALERT_WEBHOOK_URL` on firing/escalation/reminder/resolution with a one-hour cooldown and the outcome recorded on the alert row (migration `0096`); evaluation runs every five minutes in the worker and API processes with one advisory-lock runner per pass | No assignment or per-event detail view; paging reaches nobody until the operator sets the webhook URL and test-fires it | Assignment/detail view ~0.5 day; operator webhook setup |
| 9   | Privacy                    |  70 | Live privacy page linked from Legal & Privacy; customer account export/deletion controls in account settings; retention pruning jobs                                                                                                                           | No admin data-subject-request queue or retention status view                                                                                   | 1–2 days                                                                       |
| 10  | Cookies                    |  65 | Live cookie policy page linked from the console                                                                                                                                                                                                                | No consent-state reporting in the console                                                                                                      | 0.5–1 day                                                                      |
| 11  | Legal                      |  70 | Legal & Privacy page links the live privacy, terms, cookie, refund and security pages exactly as customers see them                                                                                                                                            | No version/approval history in the console; legal text changes go through release review                                                       | 0.5 day (version stamp display)                                                |
| 12  | AI monitoring              |  85 | AI Models page: messages, tokens and stored per-message cost for 24h/7d/30d from real message rows; every reply path (workspace chat send/regenerate/stream, widget, omnichannel, public API) now writes `cost_usd` plus an explicit `cost_status` (recorded / estimated for streams / no_model_call / usage_unavailable), and coverage is measured against AI replies only (customer and human-written rows excluded) | Rows written before this change and replies whose model reported no token split still lack a stored cost, so older windows remain a floor; auxiliary calls (titles, follow-up suggestions) are metered separately, not attributed to a reply; no provider balance, latency or quality alerting | Provider balance check when API allows; latency/quality alerting ~1 day |
| 13  | Automation                 |  85 | Automation page: workflows by status, runs in 24h by status, 7-day run total from the workflow store, plus background-worker heartbeat state (alive/stale/never-seen with age, host, pid and version per worker row) and a recorded `worker_stale` alert when heartbeats exist but none is recent; alert evaluation is scheduled every five minutes across worker and API processes (one advisory-lock runner per pass) with operator paging on transitions, and the same pass is runnable on demand from the Operational alerts panel on the Errors page (confirmation dialog, audit-logged, list reloads from the server afterwards); the panel lists every recorded alert with severity, status, occurrence count, last evaluation and the exact paging outcome (sent/failed/pending/not configured — nobody paged until the operator webhook is set) | No per-run drill-down or pause control from admin | 1 day (drill-down/pause) |
| 14  | Backup                     |  80 | Host-recorded backup/restore-drill status records (`backup_status_records`, migration `0090`, service-only RLS): backup/drill scripts record each run through the fail-closed token endpoint, platform admins can record manual runs (audit-logged), and the Backups page shows last success/drill, age, size, location label and staleness warnings (36h / 35d) with honest never-recorded state; directory visibility from `ORAONE_BACKUP_DIR` remains a secondary signal without leaking paths; encrypted backup + restore-drill runbook (`BACKUP-RESTORE.md`) | Recording must be switched on by the operator (token + URL on host and backend) and a first real backup + drill record captured; the schedule itself and stale-state alerting are not in the console | Operator activation + first records (~0.5 day on host); stale alert webhook 0.5 day |
| 15  | UI                         |  85 | Grouped sidebar, live panels with loading/error/empty states, confirmation dialogs on writes, mobile navigation                                                                                                                                                | New pages have unit tests but no visual-regression pass yet; Admin Settings still needs-setup                                                  | 0.5 day visual pass                                                            |
| 16  | Testing                    |  85 | Backend and frontend suites cover admin authz sweep, platform-admin units, logs, config, users, support, and now console-health helpers + panels                                                                                                               | No seeded-super-admin end-to-end journey in CI                                                                                                 | 1 day                                                                          |
| 17  | Targets                    |  68 | Error-rate target (< 0.5% 5xx) defined in code and shown live against measurement; latency target defined (average recorded response duration ≤ 1000ms over the trailing two hourly buckets, ≥100 samples, configurable/disableable via `ORAONE_LATENCY_ALERT_THRESHOLD_MS`) and tracked by the `latency_breach` alert evaluation every five minutes; support-response targets defined (start within 24 hours, resolve within 72 hours of receipt) and tracked live on the Support page with per-ticket state, counts by SLA state and an SLA filter | No uptime SLO defined or tracked in the console; latency target is alert-tracked, not yet shown as a live console figure | 0.5 day to define the uptime SLO, then instrumentation; latency live figure ~0.5 day |
| 18  | Sidebar / navigation       |  90 | 24 grouped destinations (Platform, Commercial, Operations, Control) including Automation, Backups and Legal & Privacy; route manifest and sitemap rules updated                                                                                                | Admin Settings destination has no live panel yet                                                                                               | 0.5 day                                                                        |
| 19  | Priorities                 |  90 | This checklist is the priority record; order below                                                                                                                                                                                                             | Needs review after each release                                                                                                                | —                                                                              |
| 20  | Overall / master checklist |  82 | Mean of sections 1–19 (1552/19 = 81.68, rounded) | — | — |

## Priorities (section 19)

P0 — trust and safety of the numbers themselves:

1. Page an operator when the < 0.5% error-rate target is breached.
   Built: breach, stale-worker and unacknowledged-security
   evaluations record firing/resolved alerts (`operational_alerts`,
   migration `0094`), run every five minutes across worker and API
   processes (one advisory-lock runner per pass), and page
   `ORAONE_OPERATOR_ALERT_WEBHOOK_URL` on firing, escalation,
   still-firing reminder and resolution with the outcome recorded
   (migration `0096`). Remaining gap is operator setup: set the
   webhook URL and test-fire it, or nobody is paged. (operator)
2. Activate backup status recording on the host (token + URL) and
   capture the first real backup + restore-drill records; the record
   store, endpoint, script hooks and console warnings are built.
   (~0.5 day, operator)
P1 — operator workflow:

3. Support ticket status/assignment and SLA tracking — built end to
   end (migration `0098_support_ticket_workflow`, audit-logged
   endpoints, console Support page start/resolve/reopen/assign
   controls, SLA targets with per-ticket state, counts and filter);
   remaining gap is in-console reply. (1–2 days)
4. Per-user account controls and detail — built (role change, suspend
   with session revocation, reactivate, sign out everywhere;
   confirmation-gated, audit-logged, hierarchy-guarded; read-only
   detail with workspace memberships and recorded usage). Remaining
   gap is membership-list pagination beyond 100 rows, only if a real
   account needs it. (~0.5 day)
5. Security-event acknowledge/resolve — built (migration
   `0093_security_event_triage`), and the unacknowledged-age alert
   (`security_unacknowledged`, over 24 hours open) is evaluated on
   schedule and paged like the others; remaining gap is the
   operator webhook setup in item 1.
6. Worker heartbeat — built (migration `0092_worker_heartbeats`),
   the stale-worker alert (`worker_stale`) is evaluated on schedule
   (including by API processes, so a dead worker still pages), and
   operator paging is built; verify the console shows the worker
   alive after deploy and complete the webhook setup in item 1.

P2 — completeness:

7. Latency SLO defined and alert-tracked (`latency_breach`, average
   recorded duration over the trailing two hourly buckets); define
   uptime/support SLOs and show all targets beside the error target
   in the console. (~0.5 day + instrumentation)
8. Privacy request queue, cookie-consent reporting, legal version stamps.
   (~2 days total)
9. Admin Settings live panel; visual-regression pass for new pages;
   seeded-super-admin e2e journey. (~2 days total)

Billing and invoices (sections 6–7) stay intentionally at their honest
free-beta state until a paid-launch decision is made; nothing in this
console should simulate payments before then.

## How to re-audit

1. Sign in as a platform admin and open every sidebar destination; each
   page must show real data, an honest empty state, or an explicit
   needs-setup note — never sample records.
2. Check Monitoring: error rate shows a measurement or "No data yet",
   with the 0.5% target and its scope stated (persisted hourly buckets
   across all workers, or the labelled per-worker fallback).
3. Check Infrastructure: only probed services say operational/down; Background workers says operational only with a heartbeat under 90 seconds old, stale after that, unknown before the first one.
4. Update the percentages and date in this file in the same change that
   moves a section.
