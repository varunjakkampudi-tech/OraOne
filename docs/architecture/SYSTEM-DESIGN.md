# System design: capacity, scaling choices and triggers

Audit of the classic system-design concepts against the code as shipped
(single host, Docker Compose: Caddy → frontend + FastAPI backend (2 Gunicorn
Uvicorn workers, 1.0 CPU / 1 GiB) + background worker + PostgreSQL 16 with
pgvector (1.0 CPU / 1 GiB, `max_connections=60`) + Redis 7 (256 MB,
`noeviction`, AOF)). Each concept is marked **implemented**, **deliberately
deferred** (with the measurable trigger that changes the answer), or
**fixed in this audit**. No component is added for show: at free-beta scale
a Kafka cluster or a sharded database would be cost and failure modes with
no load to justify them.

## Capacity numbers (current deployment)

Assumptions are labelled; everything else is read from
`docker-compose.prod.yml`, `backend/gunicorn.conf.py` and
`backend/app/database/session.py`. The arithmetic is executable in
`backend/app/services/capacity.py` and the connection budget is enforced at
startup (`app.core.startup_checks` refuses a worker/pool layout whose peak
exceeds 80% of `POSTGRES_MAX_CONNECTIONS`).

| Resource | Budget | Derivation |
| --- | --- | --- |
| Postgres connections | 20 peak of 60 (48 allowed) | (2 API workers + 1 worker + 1 migrate) × (pool 2 + overflow 3) |
| API concurrency | 2 processes, async I/O-bound | 2 workers per CPU, 256 MiB/worker + 256 MiB reserve in 1 GiB |
| Per-caller request ceilings | auth 10/min, AI 20/min, API 120/min, webhook 600/min/IP | rate-limit tiers (`middleware/rate_limit.py`) |
| AI reply throughput (bound) | ~60/min platform-wide **if** a chat request holds its DB connection for a 10 s model call | Little's law: 10 pooled API connections ÷ 10 s latency = 1/s. Assumption to verify with pool metrics; if sessions commit/release before the model call, the bound is CPU/provider instead |
| Webhook outbox drain | ≤20 rows per 5 s poll per worker ≈ 4/s sustained | `_BATCH_SIZE=20`, `_POLL_SECONDS=5` (`services/webhook_outbox.py`) |
| Redis | 256 MB hard cap, `noeviction` | ~90 B/key overhead + value; 100k small keys ≈ 19 MB. Writes fail loudly rather than evicting sign-in codes |
| Embeddings | 4 KiB/chunk raw (1024-dim float32) | 100k chunks ≈ 400 MiB before row + HNSW index overhead |
| Host memory | ≈3.7 GiB of container limits | Postgres 1 GiB + backend 1 GiB + workers/frontend 512 MiB each + Redis 384 MiB + proxy 256 MiB; host needs ≥4 GiB |

Worked estimation example (assumptions, not measurements): 100 active
businesses × 50 visitor chats/day × 6 messages = 30k messages/day. At
~1 KB/message row that is ~30 MB/day, ~11 GB/year before indexes — years
of headroom on one Postgres volume. The binding constraints at this scale
are AI latency/concurrency and the single host, not storage.

## Concept by concept

### Estimation / capacity — implemented (this audit)
Pool math existed only as comments. Now `app/services/capacity.py` provides
the connection budget, Little's-law helpers and storage/Redis estimators,
startup refuses an oversized layout, and this page records the numbers.
Next step when traffic is real: replace assumptions with measured p95
latency and pool-wait metrics (histograms already exist in
`services/metrics.py`).

### Load balancing — implemented for one upstream, ready for more
Caddy is the single entry point and now uses `lb_policy least_conn`
(suits long AI/streaming requests), an active liveness health check
(`/api/health`, 10 s) and passive failure ejection (`fail_duration`,
`max_fails`). The API is stateless — sessions, rate limits and idempotency
live in Redis/Postgres — so no sticky sessions. **Trigger to add replicas:**
sustained backend CPU >70% or p95 latency breaching target at peak; then
list the extra upstream addresses in the `Caddyfile` (and raise the
connection budget with it — the startup guard will say so).

### SQL vs NoSQL — SQL, deliberately
PostgreSQL is the system of record: tenant isolation needs RLS and
transactions (billing, metering, booking conflicts), semi-structured data
uses JSONB, embeddings use pgvector with an HNSW index — one store, one
backup, one consistency model. Redis holds only ephemeral shared state
(rate limits, idempotency, sign-in codes, entitlement cache) where loss is
recoverable or fail-closed. A document store would add a second
consistency/backup story for data that is fundamentally relational.
**Trigger to revisit:** a workload that is append-only, schema-free and
write-heavy enough to hurt Postgres (e.g. raw analytics events at
>1k writes/s) — then a columnar/event store for that workload only.

### Sharding — deferred, key already chosen
Every tenant table carries `organization_id` and RLS scopes by it, so the
shard key exists. One Postgres primary is nowhere near its ceiling at
beta scale. **Triggers (any, sustained):** database >200 GB, primary CPU
>70% at peak after indexing/caching, write throughput saturating one
primary, or a residency requirement per region. First steps before
sharding: read replica for analytics, table partitioning for the largest
append-only tables (messages, audit, api logs), then shard by
`organization_id`.

### Caching — implemented, with invalidation rules
Redis-backed shared cache (`services/cache.py`) for entitlements,
rate-limit/idempotency state and sign-in codes; widget public config
cached 30 s (never unknown/draft/paused widgets; message endpoints always
re-check the live row); hashed static assets `immutable` for a year at the
edge; feature flags `private, max-age=60`. Knowledge answers are
deliberately **not** cached — a stale grounded answer is a correctness
bug. Cache hit/miss/error counters are recorded per namespace.

### Queues / Kafka — Postgres outbox queues, Kafka deferred
Durable work uses database queues with `FOR UPDATE SKIP LOCKED` claims:
webhook outbox (retry with exponential backoff, dead-letter after 5
attempts), crawler frontier, escalation/marketing/campaign senders, stuck
-job sweeper. This gives at-least-once delivery with the same transaction
as the business write — no dual-write problem. **Kafka triggers
(sustained):** outbox drain lag growing at >~50 events/s, multiple
independent consumers needing replay of the same stream, or event
retention/ordering requirements a table cannot meet. Until then Kafka is
operational theatre.

### Consistent hashing — not applicable yet
There is one Redis and one Postgres; nothing is partitioned across nodes,
so there is no ring to keep consistent. If Redis outgrows one node, Redis
Cluster's hash slots (not a client-side ring) are the managed answer; a
hand-rolled consistent-hash ring would only be justified for a self-built
cache fleet, which this product should not build. **Trigger:** Redis
memory or ops/s saturating one node after key-size/TTL hygiene.

### CAP — CP for the record, bounded AP at the edges
Single Postgres primary: under a partition the system chooses consistency
— writes fail rather than diverge (no multi-primary conflict story for
billing/tenancy). Deliberate, bounded availability trade-offs: webhook
rate limiting fails open (signed, provider-retried deliveries must not be
dropped), widget config may be ≤30 s stale for the loader payload only,
entitlement snapshots are TTL-cached. Auth/AI/API rate limits and
idempotency fail closed when Redis is down. Every trade-off names its
staleness bound; none touches money or tenant isolation.

### Rate limiting — implemented, boundary burst fixed (this audit)
Tiered sliding-window counters in Redis, keyed by verified user or
trusted-proxy-aware client IP, with per-tier fail-open/closed policy. This
audit replaced the fixed window (which allowed 2× the limit across a
window boundary) with a weighted sliding-window estimate, accurate
`Retry-After`, and `X-RateLimit-*` headers. AI spend is additionally
bounded by per-organization quotas/budgets in the service layer.

### Idempotency — implemented, key bounds added (this audit)
Opt-in `Idempotency-Key` middleware: principal+method+path+project-scoped,
request-fingerprint checked (key reuse with a different body → 422),
lock with heartbeat for slow mutations, 24 h replay of successful
non-secret responses, fail-closed 503 when Redis is down. Provider
webhooks dedupe on durable receipt rows; outbound email reuses a stable
provider idempotency key across retries. This audit bounds key length
(≤255 printable ASCII) so keys cannot bloat the `noeviction` Redis, and
corrects the docstring (DELETE is naturally idempotent, not cached).

### Also fixed in this audit
Postgres `statement_timeout` (30 s), `lock_timeout` (5 s) and
`idle_in_transaction_session_timeout` (60 s), env-tunable: previously one
stuck query could hold one of only five pooled connections per worker
indefinitely and starve the rest.
