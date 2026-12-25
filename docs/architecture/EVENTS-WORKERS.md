# Events and workers

Business events needing asynchronous delivery are persisted into an outbox. The worker claims pending work, delivers webhook endpoints with bounded retries, records per-endpoint results, and applies terminal handling for exhausted attempts.

Webhook destinations are validated at create/update time and revalidated before delivery. Redirects are disabled. Deployment egress controls remain defense in depth.

The worker is separate from the API container in the production-like Compose file. Do not hold a database transaction open while waiting on remote HTTP. Required evidence includes connection failures, HTTP 5xx, timeout, partial fan-out, restart, and duplicate-delivery behavior.

## Webhook outbox drills

Delivery is at-least-once: every attempt for an outbox row carries the same
`evt_outbox_<id>` event/delivery id, and an endpoint that already succeeded
for that id is skipped on retry, so receivers can dedupe on the id. Failed
rows retry in up to 5 outbox rounds, waiting 5s, 10s, 20s and 40s between
rounds; each round tries up to 3 times (1.5s and 4s apart), so one event can
produce up to 15 requests. Exhausted rows move to the terminal dead-letter state
(`failed`, with `processed_at` set) and are never picked up again. A worker
restart resumes due `pending` rows on its first tick; rows stuck in
`processing` for over 120 seconds (crash mid-delivery) are reclaimed —
counting as an attempt, so a payload that crashes the worker still
dead-letters instead of looping. Requests are HMAC-SHA256 signed
(`X-OraOne-Signature: t=<ts>,v1=<sig>`), time out after 10 seconds, do not
follow redirects, and treat any non-2xx response as a failure.

Evidence: `backend/tests/test_webhook_outbox_drills.py` covers restart
pickup, stale reclaim, dead-letter (endpoint-failure, exception, and
reclaim paths), send-once/no-redelivery (including concurrent delivery of
the same row), backoff scheduling, signature, timeout, and non-2xx handling
without needing a database; `backend/tests/test_webhook_outbox.py` covers
the same guarantees against real Postgres (transactional enqueue, partial
fan-out dedupe, claim races) and skips when Postgres is unreachable. Still
outstanding: a drill against a real external receiver endpoint in the
deployed environment.

## Webhook outbox sequence

<!-- diagram: docs/diagrams/webhook-outbox.mmd -->

```mermaid
sequenceDiagram
  participant B as Business operation
  participant T as Database transaction
  participant O as Outbox row
  participant W as Worker
  participant E as Endpoint
  participant D as Delivery state
  B->>T: Commit business change
  T->>O: Persist event atomically
  W->>O: Claim pending event
  W->>E: Deliver with stable idempotency key
  E-->>W: Success, HTTP failure, timeout, or connection error
  W->>D: Persist per-endpoint result and attempts
  D-->>W: Retry while bounded
  D-->>W: Dead-letter or terminal failure after exhaustion
```
