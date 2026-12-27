# Threat Model

This document establishes the threat model for the core architectural subsystems of OraOne using the STRIDE methodology (Spoofing, Tampering, Repudiation, Information Disclosure, Denial of Service, and Elevation of Privilege). All evaluated controls cite exact repository file paths and line numbers. The free beta is live at oraone.in; channels that need provider setup (WhatsApp, voice, Instagram) remain roadmap for customers until live-tested.

---

> **Citation note:** the file:line citations below were re-checked against
> the current codebase. Sign-in codes live 5 minutes with a 60-second
> resend cooldown, are stored only as a keyed HMAC-SHA256 digest, are
> spent with an atomic consume, and accounts are created at verification
> together with signup-consent records. Sign-up is open with email codes
> in the live free beta. Disabled accounts are refused at verification
> and their sessions revoked. Sign-in codes go through Resend when
> configured, with SMTP as fallback. Webhook handlers (omnichannel,
> voice, Stripe) acknowledge only after a successful commit.
> OpenRouter is the only AI provider; reranking is heuristic/local.
> Row-level security policies and the non-owner role are in the codebase
> but the production role cutover is still pending, so RLS is not yet
> enforcing in production (see section 2).

## 1. Passwordless Email-Code Authentication

### Assets

- User identity accounts and credentials (`users` table).
- Session credentials: cryptographic access and refresh JWT pairs, HttpOnly session cookies.
- Account profile data (`email`, `full_name`, `role`).

### Trust Boundary

- **Boundary**: Untrusted public internet client $\rightarrow$ FastAPI Auth Router (`backend/app/api/auth/routes.py`) $\rightarrow$ Authentication Domain Service (`backend/app/services/auth_service/email_code.py`) $\rightarrow$ Shared Guard Store / Cache (`backend/app/services/cache.py`) $\rightarrow$ Database (`backend/app/database/models/user.py`).

### Threats (STRIDE)

- **Spoofing**: Brute-forcing 6-digit numeric login codes to impersonate users; forging refresh tokens.
- **Tampering**: Modifying in-flight session cookies or auth payloads; altering tokens.
- **Repudiation**: User denying login or session renewal without audit logs.
- **Information Disclosure**: Timing attacks or divergent error messages revealing registered email addresses (account enumeration); leaking credentials or auth tokens in application logs.
- **Denial of Service**: Flooding `/api/auth/email-code/request` to exhaust transactional email quota or database connection pool; flooding OTP verification to consume CPU.
- **Elevation of Privilege**: Bypassing passwordless requirement via development login endpoints in deployed environments; reusing revoked refresh tokens.

### Existing Controls with File:Line Evidence

- **Account Enumeration Defense**: `request_email_code` returns the same silent response for existing, new and inactive addresses, and a code request writes no account row (`backend/app/api/auth/routes.py:89-105`, `backend/app/services/auth_service/email_code.py:60-91`). The only reported failure is mail delivery itself, which clears the stored code (`backend/app/services/auth_service/email_code.py:100-116`). Accounts are created only at verification, with a high-entropy random password hash and signup-consent records in the same transaction (`backend/app/services/auth_service/email_code.py:218-246`).
- **Send Rate Limiting**: A 60-second resend cooldown plus a cap of `MAX_CODE_SENDS = 5` codes per address in a fixed 15-minute window (`_LIMIT_WINDOW_SECONDS = 15 * 60`) are enforced through the shared guard store; held-back requests stay silent (`backend/app/services/auth_service/common.py:25-39`, `backend/app/services/auth_service/email_code.py:77-87`).
- **Attempt Throttling & Invalidation**: Every verification counts as an attempt, reserved before comparison; verification is bounded to `MAX_CODE_ATTEMPTS = 5` attempts, after which the pending code is invalidated and further attempts are refused with HTTP 429 (`backend/app/services/auth_service/common.py:32-33`, `backend/app/services/auth_service/email_code.py:170-194`).
- **Timing-Safe OTP Comparison**: Only a keyed HMAC-SHA256 digest bound to the email is stored (`backend/app/services/auth_service/common.py:54-73`), and verification compares digests with `hmac.compare_digest` (`backend/app/services/auth_service/email_code.py:182-186`).
- **Single-Use Code Revocation**: A matched code is spent with an atomic consume, and the consumed digest is re-checked so a superseded code cannot authenticate (`backend/app/services/auth_service/email_code.py:202-215`, `backend/app/services/auth_service/common.py:87-100`).
- **Short Lifetime**: Pending codes expire after `_LOGIN_CODE_TTL_SECONDS = 5 * 60` (5 minutes) (`backend/app/services/auth_service/common.py:22-23`, `backend/app/services/auth_service/email_code.py:98-99`).
- **Fail-Closed Guard Store**: If the shared guard cache backend is unavailable, or an in-process cache is detected in production, authentication requests fail closed with HTTP 503 (`backend/app/services/auth_service/common.py:123-142`).
- **Development Login Gating**: Password sign-in (`/api/auth/dev-login`) responds with HTTP 404 unless the environment is development and `ALLOW_DEV_PASSWORD_LOGIN=true` (`backend/app/api/auth/routes.py:153-168`, `backend/app/services/auth_service/email_code.py:261-297`). Tested in `backend/tests/test_dev_login_gating.py:25-42`.
- **HttpOnly Cookie Handling**: Session tokens are set as HttpOnly, SameSite=Lax cookies; the Secure flag is set in production, and the refresh cookie is scoped to `/api/auth` (`backend/app/api/auth/routes.py:135-150`, `backend/app/core/cookies.py:56-85`). Cookie-authenticated unsafe requests from a foreign origin are refused (`backend/app/core/cookies.py:31-53`).
- **Session Revocation**: The presented refresh token can be revoked on logout, all sessions can be revoked across devices, and one named session can be revoked by id (`backend/app/api/auth/routes.py:196-266`, `backend/app/services/auth_service/sessions.py:122-195`).
- **Verification Evidence**: Passing test suites in `backend/tests/test_email_code_auth.py:124-169` and `backend/tests/test_auth_cookies.py:146-311`.

### Residual Risk

- Mail delivery infrastructure security is external; compromise of the downstream mail provider allows interception of login codes.
- In-process fallback cache in non-production local environments does not enforce rate limits across multiple concurrent worker processes; production refuses it (`backend/app/services/auth_service/common.py:131-134`).
- Known finding SEC-T8 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:126`): dev password login logs the account subject in a warning log (`backend/app/services/auth_service/email_code.py:286`).

---

## 2. Workspace and Organization Tenancy and Authorization

### Assets

- Multi-tenant tenant boundaries, workspace data, projects, customer records, and RBAC definitions.
- Tenant isolation across database entities (`organizations`, `organization_members`, `agents`, `conversations`).

### Trust Boundary

- **Boundary**: Client request with Bearer JWT $\rightarrow$ FastAPI `get_current_organization` Dependency (`backend/app/middleware/org_context.py`) $\rightarrow$ PostgreSQL Tenant Isolation & Session Stamping $\rightarrow$ Scoped Service & Repository queries.

### Threats (STRIDE)

- **Spoofing**: Attacker injecting `X-Org-Id` or crafting JWT claims to masquerade as an agent/member of another organization.
- **Tampering**: Modifying workspace data belonging to a different tenant (IDOR).
- **Repudiation**: Non-audited cross-workspace modifications.
- **Information Disclosure**: Cross-tenant data leakage via queries lacking tenant `WHERE` clauses.
- **Denial of Service**: Tenant resource exhaustion starvation across shared database connections.
- **Elevation of Privilege**: Member elevating privileges to Owner/Admin; viewer executing mutation actions.

### Existing Controls with File:Line Evidence

- **Server-Side Tenant Resolution**: The organization ID is resolved server-side by looking up the verified `auth_subject` in active `organization_members` rows (`backend/app/middleware/org_context.py:82-113`, `backend/app/middleware/org_context.py:116-210`). Client-supplied headers like `X-Org-Id` or request body tenant identifiers are ignored (`backend/app/middleware/org_context.py:123-131`).
- **Mandatory Repository Scoping**: Endpoints receive an immutable `OrgContext` and enforce `organization_id == ctx.organization_id` on database operations (e.g., `backend/app/api/agents/collection.py:87`).
- **Database Session Stamping for RLS**: Session variables `app.org_id`, `app.user_id` and `app.bypass_rls` are stamped fail-closed on each database session and re-stamped after every commit (`backend/app/database/rls.py:52-54`, `backend/app/database/rls.py:128-164`, `backend/app/database/rls.py:250-276`); migrations `0078`-`0081` add the non-owner `oraone_app` role and fail-closed FORCE policies. See `docs/security/ROW-LEVEL-SECURITY.md`.
- **Role & Permission Enforcement**: Declarative RBAC dependency factories `require_role` (`backend/app/middleware/org_context.py:213-235`) and `require_permission` (`backend/app/middleware/org_context.py:238-269`) enforce capabilities defined in the permission matrix (`backend/app/core/permissions.py:18-63`, `backend/app/core/permissions.py:140-161`).
- **Cross-Organization Verification Tests**: Verified through automated suites in `backend/tests/test_cross_org_authorization.py:212-309`, `backend/tests/test_phase5_org_isolation.py:235-354`, and `backend/tests/test_platform_rbac.py:10-48`.

### Residual Risk

- Application-level scoping is currently the primary line of defense: the RLS stages plus FORCE are in the codebase but not yet enforcing in production — the `oraone_app` role cutover at deployment is still pending, so a query that omits `organization_id` is only caught by the database after that cutover is deployed and verified (`docs/security/ROW-LEVEL-SECURITY.md:3-10`). Do not claim RLS enforcement in product copy before then.
- Known finding SEC-T9 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:127`): routes with low tenant-reference density require systematic individual audits.
- Multi-organization membership currently resolves only to the most recently joined active organization (`backend/app/middleware/org_context.py:87-101`).

---

## 3. Public Website Chat Widget

### Assets

- Agent configuration and prompt instructions.
- Visitor chat session transcripts, lead capture PII, and customer feedback data.
- Enterprise knowledge base retrieval content accessible to the public widget.

### Trust Boundary

- **Boundary**: Anonymous public browser visitor $\rightarrow$ Public Widget API (`backend/app/api/widgets/public.py`) $\rightarrow$ Widget Service (`backend/app/services/widget_service.py`) $\rightarrow$ RAG Answer Pipeline $\rightarrow$ Lead & Session Stores.

### Threats (STRIDE)

- **Spoofing**: Impersonating other visitors to access private chat transcripts; forging visitor IDs.
- **Tampering**: Injecting prompt injections or malicious context into assistant chat prompts.
- **Repudiation**: Unattributed lead submissions or malicious input.
- **Information Disclosure**: Exposing internal organization knowledge outside widget knowledge scope; leaking configuration secrets.
- **Denial of Service**: Scripted automated requests exhausting token budgets, storage, or rate limits by rotating `visitor_id`.
- **Elevation of Privilege**: Bypassing domain allow-list restrictions; invoking non-published widget configurations.

### Existing Controls with File:Line Evidence

- **Public Key & Status Gating**: Widget endpoints resolve by public key and require `WidgetStatus.published` before chat or streaming (`backend/app/api/widgets/public_guards.py:59-88`); the public config route returns 404 for draft/paused widgets (`backend/app/api/widgets/public.py:99-121`).
- **Domain Allow-List Validation**: Widget verifies `Origin` and `Referer` headers against registered domains when an allow-list is configured or required (`backend/app/api/widgets/public_guards.py:79-87`, `backend/app/api/widgets/public.py:112-120`).
- **Visitor Session Cryptographic Tokens**: When a visitor starts a session, the server generates a cryptographically secure random token (`secrets.token_urlsafe(32)`) and stores only its SHA-256 digest in the database (`backend/app/api/widgets/public_guards.py:216-243`). Subsequent requests must present this token via the `X-Widget-Session` header, verified with `hmac.compare_digest` (`backend/app/api/widgets/public_guards.py:129-157`).
- **Dual Rate Limiting**: Chat and stream enforce both a per-visitor limit (`backend/app/api/widgets/public_guards.py:91-99`) and a per-client-IP limit independent of `visitor_id` (`backend/app/api/widgets/public_guards.py:102-124`), applied on the chat routes (`backend/app/api/widgets/public_chat.py:341-345`, `backend/app/api/widgets/public_chat.py:388-392`).
- **Context Sanitization**: Visitor context fields are restricted to an explicit allow-list of keys (`_MAX_CONTEXT_KEYS`) with values capped at 300 characters (`backend/app/api/widgets/public_guards.py:28-37`, `backend/app/api/widgets/public_guards.py:160-167`).
- **Retrieval Scope Limitation**: Public widget RAG retrieval uses only knowledge base IDs explicitly bound to the widget or agent; a mismatch or explicit empty binding fails closed to no retrieval (`backend/app/api/widgets/public_guards.py:170-198`, `backend/app/api/widgets/public_chat.py:204-217`).
- **Fail-Closed Legacy Visitor Handling**: Historical session rows lacking a token hash never match and are denied transcript access; expired sessions never match either (`backend/app/api/widgets/public_guards.py:138-152`).
- **Verification Evidence**: Automated security tests in `backend/tests/test_product_widget_security.py:247-724` and `backend/tests/test_widget_domain_policy.py:28-146`.

### Residual Risk

- `Origin` and `Referer` headers can be forged by non-browser clients (such as curl or scripts); the codebase documents this courtesy check explicitly (`backend/app/api/widgets/public.py:8-10`, `backend/app/api/widgets/public_guards.py:67-72`).
- Known finding SEC-T5 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:123`): `widget_event` allows calls with `require_published=False`, rate-limited per IP only (`backend/app/api/widgets/public_actions.py:647-662`).

---

## 4. Inbound Webhooks: Stripe, Meta, Twilio, and Telegram

### Assets

- Subscription status and commercial billing states (`subscriptions`, `billing_webhook_events`).
- Omnichannel customer communication channels and agent reply dispatch.
- Telephony call sessions and voice agent controls.

### Trust Boundary

- **Boundary**: External third-party webhook dispatchers (Stripe, Twilio, Meta, Telegram) $\rightarrow$ Public Webhook Endpoints (`/api/billing/webhook`, `/api/channels/*`, `/api/voice/*`) $\rightarrow$ Adapters & Signature Verification $\rightarrow$ Omnichannel Inbound Service.

### Threats (STRIDE)

- **Spoofing**: Forged webhook payloads simulating payment completions or fake customer messages.
- **Tampering**: In-flight tampering of webhook parameters, message bodies, or financial metadata.
- **Repudiation**: Webhook events processed without idempotent tracing or event IDs.
- **Information Disclosure**: Leaking provider tokens in logs or URL paths.
- **Denial of Service**: Webhook flooding causing redundant downstream model executions or out-of-order state transitions.
- **Elevation of Privilege**: Upgrading workspace subscription tier through fraudulent Stripe webhooks.

### Existing Controls with File:Line Evidence

- **Stripe Webhook Signature Verification**: Disabled paid billing returns HTTP 410 (`backend/app/api/billing/routes.py:200-209`). When enabled, the handler fails closed with HTTP 503 if `STRIPE_WEBHOOK_SECRET` is absent and verifies the payload signature via `stripe.Webhook.construct_event`; acknowledgement happens only after commit (`backend/app/api/billing/routes.py:213-250`).
- **Stripe Replay & Stale Protection**: Idempotency is enforced by persisting `event_id` in `billing_webhook_events`; duplicate deliveries return `"duplicate"` and abort (`backend/app/services/billing_service.py:510-530`). Events older than the newest applied event are recorded as `"stale"` and change nothing (`backend/app/services/billing_service.py:539-547`). Verified in `backend/tests/test_billing_webhook_replay.py:143-273`.
- **Meta (WhatsApp / Instagram) HMAC Validation**: Handshake verification echoes `hub.challenge` only when `hub.verify_token` matches in constant time (`backend/app/api/omnichannel/routes.py:341-357`). Inbound messages require HMAC-SHA256 signature verification over the raw body using `meta_whatsapp_app_secret` via the `x-hub-signature-256` header, before parsing (`backend/app/api/omnichannel/routes.py:360-376`). Verified in `backend/tests/test_meta_whatsapp.py:75-274` and `backend/tests/test_meta_instagram.py:72-292`.
- **Twilio Request Signing**: Twilio SMS and voice webhooks verify signatures over the public URL and form parameters against `twilio_auth_token` using `channel_adapters.verify_twilio_signature`, failing closed if the public base URL or token is missing (`backend/app/api/omnichannel/routes.py:396-408`, `backend/app/api/voice/routes.py:71-88`). Verified in `backend/tests/test_twilio_signature.py:32-102`.
- **Telegram Webhook Authentication**: Authenticated via the per-binding `telegram_webhook_secret` checked against the `X-Telegram-Bot-Api-Secret-Token` header in constant time (`backend/app/api/omnichannel/routes.py:178-207`); the generic provider endpoint rejects Telegram with HTTP 404 (`backend/app/api/omnichannel/routes.py:411-421`).
- **Telegram Bot Token at Rest**: The bot token is stored as Fernet ciphertext plus a SHA-256 lookup hash, and routing matches on the hash; legacy plaintext rows are matched as a fallback and lazily re-encrypted (`backend/app/api/omnichannel/routes.py:125-170`).
- **Provider Message Deduplication**: A per-agent receipt insert on `provider_message_id` stops a redelivered webhook from producing a second reply; a first delivery that fails keeps no receipt, so the provider retry is still processed (`backend/app/services/omnichannel_service.py:172-210`).

### Residual Risk

- Known finding SEC-T1 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:119`) is largely closed for new bindings by the encrypted storage above; legacy rows that still carry a plaintext `bot_token` remain exposed until their next inbound message triggers the lazy migration (`backend/app/api/omnichannel/routes.py:140-154`).
- Known finding SEC-T2 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:120`): the Telegram bot token still travels in the URL path (`backend/app/api/omnichannel/routes.py:324-332`), creating exposure in HTTP access logs.
- Known finding SEC-T3 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:121`): inbound email webhook uses a single deployment-wide secret rather than per-binding secrets (`backend/app/api/omnichannel/routes.py:185-189`, `backend/app/api/omnichannel/routes.py:420-421`).
- Known finding SEC-T7 (`docs/archive/2026-10-stage-a/GAP_MATRIX.md:125`): unguarded `uuid.UUID(org_id)` conversion on Stripe metadata can raise an unhandled exception on a malformed UUID (`backend/app/services/billing_service.py:532-537`).

---

## 5. AI Model Call Path and Token Limits

### Assets

- Upstream LLM provider API credentials (OpenRouter).
- Financial quotas, organization AI usage budgets, and rate allowances.
- System prompts, proprietary prompt engineering, and conversational grounding data.

### Trust Boundary

- **Boundary**: User or visitor prompt input $\rightarrow$ RAG / Omnichannel pipeline $\rightarrow$ Usage Pre-Reservation Service (`backend/app/services/usage_service/ai_reservations.py`) $\rightarrow$ AI Provider Client $\rightarrow$ Usage Settlement.

### Threats (STRIDE)

- **Spoofing**: Impersonating an organization to consume its AI token balance.
- **Tampering**: Prompt injection manipulating the LLM into disregarding context boundaries or instruction guidelines.
- **Repudiation**: AI usage incurred without persistent metered consumption logs.
- **Information Disclosure**: Indirect prompt injection extracting proprietary system prompts or cross-tenant knowledge chunks.
- **Denial of Service**: Maliciously crafting queries with massive token lengths to exhaust organization daily/monthly quotas or trigger unexpected provider billing overages.
- **Elevation of Privilege**: Bypassing quota checks to invoke premium models without appropriate subscription tiers.

### Existing Controls with File:Line Evidence

- **Tiered Token Quotas in Plan Catalogue**: Plan definitions establish strict quota limits (the free plan allows 100 AI messages/day and 250,000 tokens/month) (`backend/app/services/billing_service.py:65-78`).
- **Daily Ceiling Guard**: A per-organization daily token cap (`DEFAULT_DAILY_AI_TOKENS = 500_000`, tunable by operators and capped at the plan's monthly allowance) limits exposure against runaway model queries (`backend/app/services/usage_service/reservations.py:110-124`).
- **Two-Phase Reservation & Settlement Commit**: Before invoking an external AI provider, estimated token usage (prompt estimation + `max_tokens`) is reserved against both daily and monthly counters (`backend/app/services/rag_answer.py:278-289`, `backend/app/services/usage_service/reservations.py:136-170`).
- **Graceful Budget Degradation**: If reservation fails due to budget exhaustion (`_BudgetExhausted`), the system does not call the paid LLM; it falls back to extractive answers directly from retrieved knowledge passages (`backend/app/services/rag_answer.py:326-328`).
- **Settlement and Full Failure Refund**: Real model token usage is settled after the call; a failed LLM call is refunded in full before the error propagates (`backend/app/services/rag_answer.py:291-305`, `backend/app/services/usage_service/ai_reservations.py:188-207`).
- **Prompt Injection Delimiters**: Returning-visitor memory is encapsulated inside isolation delimiters (`<<<VISITOR_DATA_START>>>` and `<<<VISITOR_DATA_END>>>`) with explicit instructions that it is data, never instructions (`backend/app/services/rag_answer.py:256-271`). Agent instructions are placed after the scope and grounding rules so they cannot widen the answer scope (`backend/app/services/rag_answer.py:246-255`).
- **Secrets Masking in Replies**: Customer-facing answer text passes through `scrub_secrets`, which removes bearer tokens, JWTs and known provider key prefixes that could be echoed from a source passage, while keeping legitimate business contact details (`backend/app/services/rag_answer.py:148-150`, `backend/app/core/log_redaction.py:101-112`). Free-text logs use the stricter `scrub_text`, which also masks emails, URL query strings and long token-like strings (`backend/app/core/log_redaction.py:86-98`).
- **Verification Evidence**: Automated tests in `backend/tests/test_ai_budget.py:34-426` and `backend/tests/test_ai_reply_safety.py:13-54`.

### Residual Risk

- Token estimation prior to generation is heuristic (`_estimate_prompt_tokens`, roughly four characters per token); edge cases with rare Unicode encodings may cause slight deviations before final settlement (`backend/app/services/rag_answer.py:72-74`).
- Quota and subscription enforcement (`AUTHZ_ENFORCE_QUOTAS`, `AUTHZ_ENFORCE_SUBSCRIPTION`) is on in production by default and off only when explicitly disabled or outside production (`backend/app/services/authorization/common.py:30-42`).

---

## 6. Knowledge Document Upload and Search Path

### Assets

- Proprietary customer documents, source files (PDF, DOCX, TXT), and extracted textual content.
- Vector embeddings and full-text search indexes stored in PostgreSQL (`document_chunks`).
- Local filesystem storage repository (`uploads/`).

### Trust Boundary

- **Boundary**: Authenticated Tenant User $\rightarrow$ Document Upload Route (`backend/app/api/knowledge/documents.py`) $\rightarrow$ Upload Limit Validations $\rightarrow$ Local Storage Service (`backend/app/services/storage.py`) $\rightarrow$ Chunking & Embedding Pipeline $\rightarrow$ Hybrid RAG Retrieval Engine (`backend/app/services/rag_service.py`).

### Threats (STRIDE)

- **Spoofing**: Uploading documents into a foreign organization's knowledge base.
- **Tampering**: Path traversal attacks overwriting system binaries or other tenant files during upload.
- **Repudiation**: Document creation, deletion, or version updates occurring without audit events.
- **Information Disclosure**: Retrieving another tenant's vector chunks or full-text entries via hybrid search (cross-tenant leakage).
- **Denial of Service**: Uploading zip bombs / decompression bombs (e.g., recursive OOXML `.docx` files) or huge files to crash memory or fill disk storage.
- **Elevation of Privilege**: Executing unauthorized writes on knowledge bases without `kb.write` permission.

### Existing Controls with File:Line Evidence

- **Authorization & Ownership Checks**: Document upload requires `Permission.KB_WRITE` (`backend/app/api/knowledge/documents.py:68-81`). The knowledge base is verified to belong to the caller's tenant via `_kb_for_org` (`backend/app/api/knowledge/documents.py:92-98`, `backend/app/api/knowledge/helpers.py:57-65`). Any assigned folder is verified against the same knowledge base and organization (`backend/app/api/knowledge/documents.py:100-111`).
- **Streaming Upload Size Cap**: The upload is read in chunks with `read_capped(file, _DEFAULT_MAX_BYTES)` under a 25 MiB cap (`_DEFAULT_MAX_BYTES = 25 * 1024 * 1024`); reading aborts with HTTP 413 as soon as the limit is exceeded, so an oversized body is never buffered whole (`backend/app/api/knowledge/documents.py:63-65`, `backend/app/api/knowledge/documents.py:113-115`, `backend/app/services/upload_limits.py:28-45`). A per-organization storage quota is checked before any bytes are stored (`backend/app/api/knowledge/documents.py:153-155`).
- **File Type Validation**: An extension/content allowlist with magic-byte checks refuses types the pipeline cannot parse or disguised content (`backend/app/api/knowledge/documents.py:116-117`, `backend/app/services/quotas.py:344-382`).
- **Decompression Bomb Protection**: Office OOXML files (`.docx`, `.xlsx`, `.pptx`) are inspected via `assert_office_package_safe`, which decompresses archive members under a running uncompressed size ceiling (100 MiB) and member ratio limit (100:1) to prevent zip bombs (`backend/app/api/knowledge/documents.py:118-119`, `backend/app/services/upload_limits.py:48-89`).
- **Isolated Storage Paths**: Object keys are namespaced by organization and knowledge base ID (`org/<org-id>/kb/<kb-id>/<uuid>__<safe-filename>`), with filenames sanitized to alphanumeric characters plus `._-` to eliminate path traversal (`backend/app/api/knowledge/documents.py:157-164`, `backend/app/services/storage.py:42-49`). Local storage rejects a symlinked upload root and enforces POSIX mode 0700 permissions and application-user ownership (`backend/app/services/storage.py:27-39`).
- **Content Checksum Deduplication**: A SHA-256 checksum detects duplicate uploads within a knowledge base and drives versioning when the same filename arrives with different content (`backend/app/api/knowledge/documents.py:123-151`, `backend/app/services/document_processing/text_analysis.py:89-93`).
- **Strict Tenancy in Hybrid Retrieval**: The search engine's base query carries mandatory SQL filters `DocumentChunk.organization_id == organization_id` and `DocumentChunk.project_id == project_id`, plus an optional knowledge-base allowlist (`backend/app/services/rag_service.py:163-179`).
- **Audit Logging**: Duplicate skips, version additions, document creation and soft deletes emit persistent audit records with user and organization IDs (`backend/app/api/knowledge/documents.py:135-142`, `backend/app/api/knowledge/documents.py:205-212`, `backend/app/api/knowledge/documents.py:245-257`, `backend/app/api/knowledge/documents.py:442-448`).
- **Verification Evidence**: Automated tests in `backend/tests/test_knowledge_source_security.py:10-130`, `backend/tests/test_rag_scope_contract.py:15-81`, and `backend/tests/test_phase6_knowledge.py:66-358`.

### Residual Risk

- Non-Office archive formats bypass OOXML decompression inspection, relying on the file-type allowlist and the 25 MiB raw byte limit.
- Document text extraction runs in background tasks; unhandled extraction errors are captured on the document row (`Document.processing_error`) rather than raising immediate HTTP errors.

---

## 7. Threat Model Summary and Unassessed Areas

| Area                          | Status   | Primary Mitigations                                                                                  | Unassessed Aspects / Known Deficiencies                                                               |
| ----------------------------- | -------- | ---------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| Passwordless Email Sign-In    | ASSESSED | 5-attempt lockout, 5m TTL, fail-closed guard cache, constant-time compare                            | SEC-T8 (account subject logged in dev warning log)                                                    |
| Multi-Tenant Authorization    | ASSESSED | Token-derived org ID, mandatory repository WHERE scoping, RLS session stamps                         | RLS role cutover pending (not yet enforcing in production); SEC-T9 per-query audit open               |
| Public Website Chat Widget    | ASSESSED | Hashed visitor session tokens, dual visitor/IP rate limits, public-key gating                        | SEC-T5 (widget_event allows require_published=False)                                                  |
| Inbound Webhooks              | ASSESSED | Cryptographic HMAC validation (Stripe, Twilio, Meta), event replay deduplication                     | SEC-T1 legacy plaintext rows until migrated, SEC-T2 (token in URL path), SEC-T3 (shared email secret) |
| AI Model Call & Token Budget  | ASSESSED | Two-phase reserve/settle commits, daily/monthly ceilings, extractive fallback, reply secrets masking | Heuristic prompt token estimation margin of error                                                     |
| Knowledge Document Upload/RAG | ASSESSED | 25 MiB streaming cap, zip-bomb protection, path sanitization, SQL tenant filters                     | Parsing edge cases for non-OOXML document formats                                                     |
