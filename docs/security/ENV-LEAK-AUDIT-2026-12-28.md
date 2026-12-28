# Backend security and environment-leak audit — 28 December 2026

Scope: the local checkout only (secrets in the repository, client bundle
and source maps, logs and error responses, env-template coverage,
CORS/CSP/security headers, auth/RBAC/RLS stamps, SSRF/egress, uploads,
rate limits, dependency audit wiring, secret-scanner allowlist). No live
system was touched and no secret values are recorded here.

## Findings fixed

### Medium

1. **Log/error scrubbing missed credential shapes.**
   `scrub_text` kept URL userinfo passwords and token-bearing URL path
   segments (share links, the Telegram webhook path), missed
   JSON-shaped `"password": "..."` pairs, and neither scrubber knew the
   credential shapes of providers this platform uses (Resend, Google
   OAuth/API keys, Meta access tokens, Twilio API keys, Telegram bot
   tokens). All are now redacted; host names and ordinary route words
   stay readable. Regression tests: `backend/tests/test_env_leak_audit.py`.

2. **Admin configuration console accepted any value shape for any key.**
   A draft could retarget a credential-bearing endpoint (provider base
   URL, SMTP host, Redis, tracing) at a plain-HTTP or private host,
   widen credentialed CORS, trust every proxy, enable development
   password sign-in in the production bucket, or effectively disable a
   rate limit with an absurd number. Draft writes now validate per key:
   URL keys must be credential-free http(s) (https and non-private in
   production; the production provider base URL must be an
   openrouter.ai endpoint, because the stored API key is sent there),
   CORS origins must be exact, trusted proxies must parse and cannot be
   `0.0.0.0/0`, switches must be true/false, numeric limits are bounded,
   and host/path/log-level values must match their shape.

### Low

3. **Production startup accepted unsafe provider configuration.** A
   plain-HTTP `OPENROUTER_BASE_URL` (the API key is sent to it),
   placeholder `SECRET_KEY` / `EMAIL_INBOUND_SECRET` values, and the
   public sequential 0..31 test Fernet key as
   `INTEGRATIONS_ENCRYPTION_KEY` are now refused in production-like
   environments. Test fixtures that used the sequential key as a
   "valid-shaped" value were moved to a repeated-byte fake.

4. **Secrets inventory returned exact secret lengths.** The masked
   inventory no longer includes a `length` field; set/unset plus a
   four-character tail (long values only) is enough to identify a key.

5. **JWT extra claims could replace reserved claims.** Caller-supplied
   extra claims can no longer override subject, issuer, expiry, issued-at,
   token use or token id; reserved claims always win.

6. **Client bundle env guard.** Everything under `VITE_` is inlined into
   the public browser bundle. The build now refuses secret-named
   `VITE_` variables (`SECRET`, `TOKEN`, `PASSWORD`, `PRIVATE`,
   `API_KEY`, `CREDENTIAL`) and pins `build.sourcemap: false` so source
   maps cannot be enabled by accident.

7. **Docker build contexts could ingest credential files.** Both
   `.dockerignore` files now exclude `*.pem`, `*.key`, `*.p12`, `*.pfx`
   and SSH key names (the backend context already excluded `*.pem`).

8. **Env templates are scanner-allowlisted.** The secret scanner skips
   the four `.env*.example` templates so placeholders do not fail CI.
   A test now guards that secret-named template entries (and the
   password segment of credential-bearing URLs) stay empty or visibly
   placeholder, so a real credential pasted into a template fails the
   suite even though the scanner would skip the file.

## Checked, no change needed

- **Repository secrets:** a pattern scan of every tracked file found
  only documented test fixtures (fake Stripe/Resend shapes, sequential
  Twilio-shaped IDs, the documented example AWS key id in the scanner
  allowlist). The allowlist itself is narrow: templates, `ci-only-*`
  values, placeholder words, and three named fixtures.
- **Env-template coverage:** already enforced both directions by
  `test_env_template_coverage.py` (code-read names templated or
  allowlisted with a reason; no stale template names; registry keys in
  the right template; dev/production parity).
- **CORS/CSP/headers:** dashboard CORS is exact-origin and fails closed
  in production; the public widget policy reflects origins only on the
  cookie-free, domain-checked widget prefix. Caddy, the web app and the
  API set matching CSP (API: `default-src 'none'`), frame denial,
  `nosniff`, referrer, opener and permissions policies; HSTS is sent
  over HTTPS. API docs/OpenAPI are not served in production-like
  environments. Residual: `img-src https:` allows external images
  (customer logos/avatars) and inline script/style remain for the
  streaming bootstrap and React style props, as documented in the
  Caddyfile.
- **Auth/RBAC/RLS:** HS256 verification pins algorithm, issuer, expiry
  and token use; refresh tokens are opaque and revocable; cookies are
  HttpOnly/SameSite=Lax (Secure in production) with an origin check on
  cookie-authenticated writes; development password sign-in requires
  explicit development environment plus opt-in; seed accounts refuse to
  run outside development; org/platform context stamps RLS session
  state fail-closed and re-stamps after commit.
- **SSRF/egress:** user-supplied URLs (crawler, knowledge sources,
  webhooks, workflow webhooks) resolve once, require every address to
  be public, pin the connection to the validated IP with original
  Host/SNI, re-validate every redirect hop, and cap response bodies
  while streaming. Fixed-host provider calls use capped streaming
  reads. Webhook redirects are disabled.
- **Uploads:** every upload route has an edge size precheck plus a
  capped in-route read; document types check extension, declared type
  and magic bytes; office packages are inspected for decompression
  abuse; brand assets accept signature-checked raster images only (no
  SVG); storage keys are server-built and the upload root must be
  owner-held and not a symlink.
- **Rate limits:** tiered fixed windows (auth, email-change, AI,
  webhook, API) keyed by verified JWT subject or client IP; forwarded
  headers are trusted only from configured proxies with a
  chain-walking check; auth/AI/email-change tiers fail closed when the
  shared store is down (API tier too in production; signed provider
  webhooks stay fail-open by design).
- **Error responses:** validation errors never echo submitted input;
  unhandled exceptions return a generic envelope with a request id;
  access logs record route templates, never raw paths.
- **Dependencies:** CI runs the secret scan over full history,
  `bun audit --audit-level=high`, and `pip-audit` with one registered,
  dated exception (see `RISK_EXCEPTIONS.md`); Dependabot proposes
  weekly grouped updates for bun, pip and GitHub Actions; workflow
  actions are pinned by commit SHA with least-privilege permissions.
  The audit endpoints were not reachable from the audit environment
  (registry returned 403), so dependency results rely on CI.

## Residual risks / accepted

- A super-admin is platform-owner level: the configuration console can
  still change operational values (caps, notification addresses, legal
  versions) within the validated shapes above. Draft + publish +
  reason + audit remain the controls; plaintext secrets are never
  returned.
- The widget CORS policy reflects any origin on `/api/widget/*` by
  design (embeddable on customer sites); protection is the public key,
  per-widget domain allow-list, session tokens and rate guards.
- Dependency and secret-scan results are CI-owned; re-check the
  registered Pillow exception by its recorded date.
