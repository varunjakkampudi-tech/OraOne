# Teach from escalation — ranked implementation spec

Status: **not built** (verified 28 December 2026: no teach endpoint, no
teach UI, no taught-answer record; escalations support assign, internal
notes, resolve and reopen only). This is the competitor-gap feature where a
staff member answers a question the assistant could not, and one tap turns
that answer into knowledge so the assistant answers it next time.

It is deliberately **not** a quick add. Each blocker below was checked
against the code; building around any of them silently would publish
unreviewed text to visitors or teach the wrong assistant.

## Why it is not small today

1. **No agent on the escalation.** `escalations` carries organization,
   project and optionally conversation — not which agent or knowledge base
   failed. A project can hold several knowledge bases, and only `active`
   ones answer. Guessing the target base teaches the wrong assistant.
2. **No answer field.** Internal notes are team-only by contract ("never
   sent to the visitor"). Auto-publishing a note, or the staff inbox reply,
   would break that contract and can leak contact details a visitor shared.
   The taught answer must be text a staff member explicitly approves for
   visitors.
3. **No idempotency record.** Text ingest dedupes only on identical content
   checksum in the same base. A double tap, a retry, or a re-teach with
   edited wording would create duplicate/conflicting documents. A durable
   link from escalation to taught document is required.
4. **Permission mismatch.** Escalation changes use the leads-write
   permission; knowledge writes use KB-write. Teach is a knowledge write
   and must require KB-write, or a leads-only member could publish content
   the assistant repeats to every visitor.
5. **Async processing state.** Ingest stores a document and processes it in
   the background (chunking/embedding, provider cost, quota). "Taught"
   must show pending/ready/failed honestly, and a failed embedding must not
   read as success.

## Ranked build order

### 1. Backend teach endpoint with durable link (M)

- Migration: `escalations.taught_document_id` (FK to `documents`,
  `ON DELETE SET NULL`) and `taught_at`. No other schema change.
- `POST /api/escalations/{id}/teach` with `{answer, knowledge_base_id}`:
  project-scoped load (same scope as every escalation route), KB-write
  permission, answer 1–4,000 characters, knowledge base must belong to the
  same organization and project and be `active`.
- Reuse the text-ingest path (`api/knowledge/sources.py` `_ingest`) with
  body `Question: …\nAnswer: …`, source `escalation`, so quota, checksum
  dedupe, storage, the `document.uploaded` outbox event and background
  processing all behave exactly as a pasted FAQ does.
- Idempotent: if `taught_document_id` is already set, return it (200)
  instead of creating a second document. Re-teach with a corrected answer
  is a separate explicit action that supersedes the old document, never a
  silent duplicate.
- Scrub: run the same scrubbing used for stored questions over the answer
  before ingest, and refuse answers containing the escalation's contact
  email/phone verbatim.
- Audit-log the teach (who, escalation, document, base — never the answer
  text).
- Tests: cross-project/cross-organization refusal, leads-write-only member
  refused, inactive/foreign base refused, double-tap returns the same
  document, contact-detail answer refused, processing failure surfaces as
  document status (existing behaviour).

### 2. One-tap Studio UI (S–M)

- In the escalation detail: "Teach the assistant" opens a small editor
  prefilled with the question and an empty answer box (never prefilled
  from internal notes), a knowledge-base picker defaulting to the single
  active base when exactly one exists, and a plain warning that the answer
  will be shown to visitors.
- After teaching: show document state (Preparing / Ready / Failed with
  retry route to Knowledge), and disable re-teach while a taught document
  exists. Resolving stays a separate action; teaching does not auto-resolve
  or auto-reply to the visitor.
- Tests: component tests for picker defaulting, disabled states, failure
  message; one browser journey against a real backend when that harness
  exists.

### 3. Close the loop (S, after 1–2)

- When a taught document becomes ready, offer "Reply to the visitor with
  this answer" in the inbox (staff sends it; nothing sends automatically).
- Analytics: count escalations taught vs resolved, and repeat-question rate
  after teaching, so the feature proves it reduces handoffs.

## Explicit non-goals

- No auto-teach from notes, replies or transcripts.
- No model-written answer published without staff approval.
- No teaching into a draft/archived base, and no creating a base silently
  from the escalation screen.
