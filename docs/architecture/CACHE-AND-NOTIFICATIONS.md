# Cache, Redis and owner notifications

How shared state and owner alerts behave, including when Redis is down.
Code: `backend/app/services/cache.py`, `backend/app/middleware/rate_limit.py`,
`backend/app/services/notifications.py`, `backend/app/services/escalation_service.py`.

## Shared cache namespaces

Every namespace is a separate Redis key prefix (`oraone:<namespace>:`) with
its own backend instance, so one concern cannot read or evict another's keys.
In production-like environments a missing/unreachable Redis fails closed at
startup for shared namespaces; process-local memory is a development-only
fallback, because per-worker counters would silently multiply every limit.

| Namespace                    | Holds                                                       | Tenant safety                                                             |
| ---------------------------- | ----------------------------------------------------------- | ------------------------------------------------------------------------- |
| `ratelimit`                  | Fixed-window request counters                               | Keyed by verified user id or client IP, never by caller-supplied identity |
| `widget-ratelimit`           | Public widget counters                                      | Keyed by widget/visitor/IP as resolved server-side                        |
| `api-key-rate`               | Per-API-key counters                                        | Keyed by the key's database id                                            |
| `refresh`                    | Refresh-token families, revocation cutoffs                  | Only SHA-256 digests of tokens are stored                                 |
| `auth`, `auth-guard`         | Sign-in and email-change codes, cooldowns, attempt counters | Codes stored as digests, keyed by account                                 |
| `idempotency`                | Idempotency-key locks and replay records                    | Scoped to the authenticated caller                                        |
| `oauth-state`                | Short-lived OAuth state                                     | Single-use (`consume`)                                                    |
| `platform-ai-cap`            | Daily operator AI call/token budgets                        | Platform-wide by design; no tenant data                                   |
| `widget-config`              | Public loader config + domain allow-list                    | One entry per widget, keyed by a hash of its public key                   |
| `notify-throttle`            | Owner-alert email counters                                  | Keyed by organization id and hour                                         |
| entitlements (`oraone:ent:`) | Per-organization plan snapshot, 30s TTL                     | Keyed by organization id; mutations invalidate the org entry              |

Queues are **not** in Redis: webhook delivery, escalations, daily reports and
workflow scheduling are database-backed worker loops with row locks
(`backend/worker.py`), so a Redis outage cannot lose queued work. AI usage
metering for organizations is likewise database counters with conditional
upserts; only the platform-wide operator cap lives in Redis.

## Failure policy per tier

| Tier                                    | Redis down                                     | Why                                                                                           |
| --------------------------------------- | ---------------------------------------------- | --------------------------------------------------------------------------------------------- |
| Rate limit `email_change`, `auth`, `ai` | Fail closed (503)                              | These guard credential and paid-AI abuse; running unthrottled is worse than a retryable error |
| Rate limit `api`                        | Fail closed in production, open in development | Same reasoning, relaxed locally                                                               |
| Rate limit `webhook`                    | Fail open                                      | Provider deliveries are signed and retried; dropping them loses events                        |
| Idempotency                             | Fail closed (503)                              | Never execute a mutation without its dedup protection                                         |
| Sign-in codes, refresh tokens           | Fail safely (503)                              | Sessions must not be issued or rotated against an unknown store                               |
| API-key rate limit                      | Fail closed (503)                              | A key must not become unlimited                                                               |
| Platform AI cap                         | Fail closed (call refused)                     | Never spend uncounted                                                                         |
| Entitlement snapshot                    | Bounded staleness (30s TTL)                    | Plan checks stay available; mutations invalidate                                              |
| Public widget config                    | Fail open to the database                      | Public branding payload; chat/session still check the live widget row                         |
| Owner-email throttle                    | Fail open (alert sent, bypass counted)         | Losing a lead alert is worse than one extra email                                             |
| In-app notifications                    | Database only                                  | Unaffected by Redis; deduped per admin per event                                              |

## Measurability

- `cache_operations_total{backend,namespace,operation,outcome}` counts
  get hit/miss/error, set, delete and increment per namespace, so cache hit
  rates (for example `widget-config`) are visible in the super-admin metrics
  snapshot instead of being assumed.
- `owner_notifications_total{channel,outcome}` counts in-app creations and
  email throttling/bypass.
- Entitlement cache hits/misses keep their dedicated counters.

## Public widget config cache

The loader config is fetched on every page view of every embedding site and
costs two database queries, so published widgets' sanitized config and domain
allow-list are cached for `WIDGET_PUBLIC_CONFIG_CACHE_TTL_SECONDS`
(default 30, clamped 0–300, `0` disables). Unknown, draft and paused widgets
are never cached, so publishing works immediately. Staleness is bounded by
the TTL and applies only to the loader payload: session, chat, lead and
escalation endpoints re-check the live widget row and domain allow-list in
the database on every call, so a paused widget cannot take messages from a
stale config. `widget_service.invalidate_public_config(public_key)` drops an
entry immediately where a mutation path chooses to call it.

Knowledge retrieval answers are deliberately **not** cached: an answer cache
would need invalidation across every document, website-crawl and binding
mutation, and a stale grounded answer is a correctness bug, not a speedup.
Retrieval stays database-backed and tenant-scoped.

## Owner notifications

Leads, booking requests and unanswered questions (escalations) alert the
organization's active owners/admins on two channels:

- **In-app** (Studio notification list): created for every event, works with
  no mail provider configured, deduped per admin per event
  (`type + resource`), and never carries visitor contact details in the body.
- **Email**: sent only when a mail provider is configured, once per address
  per event (recorded on the lead/booking row; escalations track notified
  addresses with retry/backoff and a dead-letter state). Only provider
  acceptances are counted or recorded as sent.

Lead and booking email is throttled per organization
(`OWNER_ALERT_EMAIL_LIMIT_PER_HOUR`, default 60, `0` disables): a lead flood
stores every lead and every in-app alert, but cannot flood admin inboxes.
The reservation is all-or-nothing per event and fails open if the cache is
unreachable. Escalation email is exempt from the throttle — it is already
deduped per conversation and a waiting visitor must not be hidden.
