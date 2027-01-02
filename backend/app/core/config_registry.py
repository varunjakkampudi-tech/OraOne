"""Single registry of the environment keys the backend reads.

Every key the application reads from the process environment (or from
``backend/.env``) is listed here once. The admin configuration console, the
startup override loader and the masking rules all read from this module, so
they cannot drift apart.

Rules for entries:
  * ``kind="secret"`` values are never returned in full by any API. The API
    returns only set / not set and, when the value is long enough, a masked
    tail of at most four characters.
  * ``console_managed=False`` keys are shown read-only. They are bootstrap or
    process-level settings (database location, signing keys, environment name,
    worker and gunicorn tuning). Changing them from a web request could lock
    the platform out or break decryption, so they stay in the deployment's
    secret store or ``backend/.env``.
  * ``environments`` lists where the key applies. Keys that a production-like
    deployment refuses to run with are marked ``required``.

Do not add keys the code does not read.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

LOCAL = "local"
PRODUCTION = "production"
ENVIRONMENTS: tuple[str, ...] = (LOCAL, PRODUCTION)

# Values from app.core.config that mean "treat as production".
PRODUCTION_LIKE_ENVIRONMENTS = frozenset({"production", "prod", "staging"})

GROUPS: tuple[str, ...] = (
    "Core",
    "Database",
    "Auth and email",
    "AI models",
    "WhatsApp",
    "Instagram",
    "Twilio",
    "Voice",
    "Google",
    "Marketing email",
    "Widget",
    "Limits",
)

# A masked tail is shown only for values long enough that four characters do
# not reveal a meaningful part of the secret.
_MIN_LENGTH_FOR_TAIL = 12
_TAIL_LENGTH = 4


@dataclass(frozen=True)
class ConfigKey:
    name: str
    group: str
    kind: Literal["secret", "plain"]
    required: bool
    description: str
    environments: tuple[str, ...] = ENVIRONMENTS
    console_managed: bool = True


def _key(
    name: str,
    group: str,
    description: str,
    *,
    secret: bool = False,
    required: bool = False,
    environments: tuple[str, ...] = ENVIRONMENTS,
    console_managed: bool = True,
) -> ConfigKey:
    return ConfigKey(
        name=name,
        group=group,
        kind="secret" if secret else "plain",
        required=required,
        description=description,
        environments=environments,
        console_managed=console_managed,
    )


REGISTRY: tuple[ConfigKey, ...] = (
    # ---- Core -------------------------------------------------------------
    _key(
        "ENVIRONMENT",
        "Core",
        "Deployment name. Only development, dev, local and test enable development behaviour; unset, empty, staging, prod, production and any other value are treated as production-like with strict startup checks.",
        console_managed=False,
    ),
    _key(
        "LOG_LEVEL",
        "Core",
        "Minimum log level for the API process, for example INFO or DEBUG.",
    ),
    _key(
        "ORAONE_VERSION",
        "Core",
        "Version label shown in health and operations pages.",
    ),
    _key(
        "FRONTEND_URL",
        "Core",
        "Public web address of the frontend. Used in links inside emails and redirects.",
    ),
    _key(
        "APP_URL",
        "Core",
        "Address the signed-in app returns to after billing and team invitation flows.",
    ),
    _key(
        "BACKEND_PUBLIC_URL",
        "Core",
        "Public address of the API. Used to build widget and branding asset URLs. Checked before the other backend URL settings.",
    ),
    _key(
        "PUBLIC_BACKEND_URL",
        "Core",
        "Fallback public address of the API for widget and branding URLs, used when BACKEND_PUBLIC_URL is not set.",
    ),
    _key(
        "BACKEND_URL",
        "Core",
        "Last-resort fallback public address of the API for widget and branding URLs.",
    ),
    _key(
        "CORS_ORIGINS",
        "Core",
        "Comma-separated list of web origins allowed to call the API. Production requires exact origins.",
        required=True,
    ),
    _key(
        "TRUSTED_PROXY_IPS",
        "Core",
        "Comma-separated proxy addresses whose forwarded client IP headers are trusted for rate limiting.",
    ),
    _key(
        "UPLOAD_DIR",
        "Core",
        "Folder on the API server where uploaded documents are stored.",
    ),
    _key(
        "RUN_BACKGROUND_WORKERS",
        "Core",
        "When true, the API process also runs the workflow scheduler and webhook outbox. Production runs these in the worker process instead.",
        console_managed=False,
    ),
    _key(
        "ENTITLEMENTS_CACHE_BACKEND",
        "Core",
        "Cache used for plan entitlements: inprocess or redis.",
    ),
    _key(
        "REDIS_URL",
        "Core",
        "Connection address of the shared Redis cache. Required in production so that rate limits and refresh tokens are shared across workers.",
        secret=True,
        required=True,
    ),
    _key(
        "OTEL_SERVICE_NAME",
        "Core",
        "Service name attached to traces sent to the tracing collector.",
    ),
    _key(
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "Core",
        "Tracing collector address. Tracing stays off when this is empty.",
    ),
    _key(
        "STRIPE_SECRET_KEY",
        "Core",
        "Stripe secret key for billing. Leave empty to keep billing in free-access mode.",
        secret=True,
    ),
    _key(
        "STRIPE_WEBHOOK_SECRET",
        "Core",
        "Signing secret for Stripe webhooks. Webhooks are refused when this is empty.",
        secret=True,
    ),
    _key(
        "GUNICORN_WORKERS",
        "Core",
        "Number of Gunicorn worker processes in production, pinned to the backend container CPU/memory limits (default 2 for 1.0 CPU / 1G).",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    _key(
        "GUNICORN_TIMEOUT_SECONDS",
        "Core",
        "Seconds before a silent Gunicorn worker is restarted.",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    _key(
        "GUNICORN_GRACEFUL_TIMEOUT_SECONDS",
        "Core",
        "Seconds Gunicorn waits for in-flight requests during a restart.",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    _key(
        "GUNICORN_KEEPALIVE_SECONDS",
        "Core",
        "Keep-alive seconds for idle client connections on Gunicorn.",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    _key(
        "GUNICORN_MAX_REQUESTS",
        "Core",
        "Requests a Gunicorn worker serves before it is recycled.",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    _key(
        "GUNICORN_MAX_REQUESTS_JITTER",
        "Core",
        "Random spread added to the recycle count so workers do not restart together.",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    _key(
        "GUNICORN_LOG_LEVEL",
        "Core",
        "Log level for the Gunicorn master process.",
        environments=(PRODUCTION,),
        console_managed=False,
    ),
    # ---- Database ---------------------------------------------------------
    _key(
        "DATABASE_URL",
        "Database",
        "Full PostgreSQL connection string. When set, the DB_* settings below are ignored.",
        secret=True,
        required=True,
        console_managed=False,
    ),
    _key(
        "ALEMBIC_DATABASE_URL",
        "Database",
        "PostgreSQL connection string used only by database migrations. Falls back to DATABASE_URL.",
        secret=True,
        console_managed=False,
    ),
    _key(
        "DB_HOST",
        "Database",
        "PostgreSQL host, used only when DATABASE_URL is not set.",
        console_managed=False,
    ),
    _key(
        "DB_PORT",
        "Database",
        "PostgreSQL port, used only when DATABASE_URL is not set. Default 5432.",
        console_managed=False,
    ),
    _key(
        "DB_USER",
        "Database",
        "PostgreSQL user name, used only when DATABASE_URL is not set.",
        console_managed=False,
    ),
    _key(
        "DB_PASSWORD",
        "Database",
        "PostgreSQL password, used only when DATABASE_URL is not set.",
        secret=True,
        console_managed=False,
    ),
    _key(
        "DB_NAME",
        "Database",
        "PostgreSQL database name, used only when DATABASE_URL is not set.",
        console_managed=False,
    ),
    # ---- Auth and email ---------------------------------------------------
    _key(
        "JWT_SECRET_KEY",
        "Auth and email",
        "Secret that signs session tokens. Must be at least 32 characters. Changing it signs everyone out.",
        secret=True,
        required=True,
        console_managed=False,
    ),
    _key(
        "SECRET_KEY",
        "Auth and email",
        "Fallback secret used to derive the integration encryption key when INTEGRATIONS_ENCRYPTION_KEY is not set.",
        secret=True,
        console_managed=False,
    ),
    _key(
        "INTEGRATIONS_ENCRYPTION_KEY",
        "Auth and email",
        "Key that encrypts stored integration tokens and console-managed configuration values. Changing it makes stored values unreadable.",
        secret=True,
        console_managed=False,
    ),
    _key(
        "JWT_ISSUER",
        "Auth and email",
        "Issuer name written into and required on session tokens.",
    ),
    _key(
        "JWT_ACCESS_TTL_MINUTES",
        "Auth and email",
        "How long an access token stays valid, in minutes. Default 15.",
    ),
    _key(
        "JWT_REFRESH_TTL_DAYS",
        "Auth and email",
        "How long a refresh token stays valid, in days. Default 30.",
    ),
    _key(
        "JWT_LEEWAY_SECONDS",
        "Auth and email",
        "Clock-skew allowance, in seconds, when checking token expiry. Default 60.",
    ),
    _key(
        "ALLOW_DEV_PASSWORD_LOGIN",
        "Auth and email",
        "Lets seeded development accounts sign in with a password only when ENVIRONMENT is exactly development and this is true. Refused in every other environment.",
        environments=(LOCAL,),
    ),
    _key(
        "SMTP_HOST",
        "Auth and email",
        "Mail server host that sends sign-in codes and invitations.",
    ),
    _key(
        "SMTP_PORT",
        "Auth and email",
        "Mail server port. Default 465.",
    ),
    _key(
        "SMTP_USER",
        "Auth and email",
        "User name for the mail server.",
    ),
    _key(
        "SMTP_PASSWORD",
        "Auth and email",
        "Password for the mail server.",
        secret=True,
    ),
    _key(
        "SMTP_FROM",
        "Auth and email",
        "Sender address on outgoing mail. Falls back to SMTP_USER.",
    ),
    _key(
        "SMTP_USE_SSL",
        "Auth and email",
        "Whether mail is sent over an encrypted connection. Set to false only for local test servers.",
    ),
    _key(
        "SMTP_USE_STARTTLS",
        "Auth and email",
        "Whether a plain SMTP connection is upgraded with STARTTLS. Default true; set false only for a local capture server without STARTTLS (for example Mailpit in CI).",
    ),
    _key(
        "RESEND_API_KEY",
        "Auth and email",
        "Resend API key that sends sign-in codes (primary provider; SMTP is the fallback). Server-side only; never shown in the console.",
        secret=True,
        console_managed=False,
    ),
    _key(
        "RESEND_FROM",
        "Auth and email",
        "Sender for sign-in codes, for example OraOne <auth@oraone.in>. The domain must be verified in Resend.",
    ),
    _key(
        "LEGAL_TERMS_VERSION",
        "Auth and email",
        "Approved Terms of Service version recorded at signup. A draft version keeps production signup closed.",
    ),
    _key(
        "LEGAL_PRIVACY_VERSION",
        "Auth and email",
        "Approved Privacy Policy version recorded at signup. A draft version keeps production signup closed.",
    ),
    _key(
        "LEGAL_MARKETING_VERSION",
        "Auth and email",
        "Marketing-consent wording version recorded at signup. A draft version keeps production signup closed.",
    ),
    _key(
        "TURNSTILE_SITE_KEY",
        "Auth and email",
        "Public Cloudflare Turnstile site key the browser renders the captcha widget with. The widget is enabled only when the secret key is also set.",
    ),
    _key(
        "TURNSTILE_SECRET_KEY",
        "Auth and email",
        "Cloudflare Turnstile secret key that verifies captcha tokens server-side. When set, sign-in code, email-change and contact requests must pass the captcha. Server-side only; never shown in the console.",
        secret=True,
        console_managed=False,
    ),
    _key(
        "SUPPORT_NOTIFICATION_EMAIL",
        "Auth and email",
        "Inbox emailed about website contact-form enquiries. Unset means submissions are stored only.",
    ),
    # ---- AI models --------------------------------------------------------
    _key(
        "OPENROUTER_API_KEY",
        "AI models",
        "API key for OpenRouter, the model provider used for AI replies and embeddings. Required for AI replies.",
        secret=True,
        required=True,
    ),
    _key(
        "OPENROUTER_BASE_URL",
        "AI models",
        "Base address of the OpenRouter API. Default https://openrouter.ai/api/v1.",
    ),
    _key(
        "OPENROUTER_MODEL",
        "AI models",
        "Default model identifier, in provider/model form, used when an agent does not choose one.",
    ),
    _key(
        "OPENROUTER_TIMEOUT",
        "AI models",
        "Seconds to wait for a model reply before giving up. Default 60.",
    ),
    _key(
        "OPENROUTER_SITE_URL",
        "AI models",
        "Site address sent to OpenRouter as the referring application.",
    ),
    _key(
        "OPENROUTER_APP_NAME",
        "AI models",
        "Application name sent to OpenRouter in requests.",
    ),
    _key(
        "AI_FORCE_MODEL",
        "AI models",
        "Pins every reply to one model, bypassing agent and organisation choices. Leave empty in normal operation.",
    ),
    _key(
        "AI_MAX_OUTPUT_TOKENS",
        "AI models",
        "Upper limit on the length of a model reply, in tokens. Default 2048.",
    ),
    _key(
        "EMBEDDING_MODEL",
        "AI models",
        "Model used to create knowledge embeddings. Default openai/text-embedding-3-small.",
    ),
    _key(
        "EMBED_DIM",
        "AI models",
        "Vector size of embeddings. Must match the database column; changing it needs a migration. Default 1024.",
        console_managed=False,
    ),
    _key(
        "EMBEDDING_TIMEOUT",
        "AI models",
        "Seconds to wait for an embedding request. Default 30.",
    ),
    _key(
        "RERANKER_PROVIDER",
        "AI models",
        "Search re-ranking provider: none, heuristic or local. Default heuristic. Remote reranker APIs are not used (OpenRouter is the only AI provider).",
    ),
    _key(
        "BGE_RERANK_MODEL",
        "AI models",
        "Local re-ranking model name, run on the API server.",
    ),
    # ---- WhatsApp ---------------------------------------------------------
    _key(
        "META_WHATSAPP_ACCESS_TOKEN",
        "WhatsApp",
        "Meta access token that sends WhatsApp replies.",
        secret=True,
    ),
    _key(
        "META_WHATSAPP_APP_SECRET",
        "WhatsApp",
        "Meta app secret that verifies WhatsApp webhook signatures. Required when a Meta token is set.",
        secret=True,
    ),
    _key(
        "META_WHATSAPP_VERIFY_TOKEN",
        "WhatsApp",
        "Verification token used during Meta's webhook handshake.",
        secret=True,
    ),
    # ---- Instagram --------------------------------------------------------
    _key(
        "META_INSTAGRAM_ACCESS_TOKEN",
        "Instagram",
        "Page or Instagram-scoped Meta access token that sends Instagram direct messages. Webhook checks use the WhatsApp app secret.",
        secret=True,
    ),
    # ---- Twilio -----------------------------------------------------------
    _key(
        "TWILIO_ACCOUNT_SID",
        "Twilio",
        "Twilio account identifier for SMS and voice. Required whenever Twilio is used: it is part of every REST URL, including when an API key authenticates the request.",
    ),
    _key(
        "TWILIO_AUTH_TOKEN",
        "Twilio",
        "Twilio account auth token. Required whenever Twilio is used: it verifies Twilio webhook signatures (an API key secret cannot), and it is the REST credential when no API key pair is set.",
        secret=True,
    ),
    _key(
        "TWILIO_API_KEY_SID",
        "Twilio",
        "Optional Twilio API key identifier. With TWILIO_API_KEY_SECRET it is preferred for REST calls (placing/fetching calls, sending messages); it does not replace the auth token for webhook signatures. Set both halves or neither.",
    ),
    _key(
        "TWILIO_API_KEY_SECRET",
        "Twilio",
        "Optional Twilio API key secret, paired with TWILIO_API_KEY_SID for REST calls. It cannot verify Twilio webhook signatures, so TWILIO_AUTH_TOKEN is still required. Set both halves or neither.",
        secret=True,
    ),
    _key(
        "TWILIO_PHONE_NUMBER",
        "Twilio",
        "Twilio phone number that sends SMS and places calls, in E.164 form.",
    ),
    _key(
        "PUBLIC_API_BASE_URL",
        "Twilio",
        "Exact public https address Twilio calls. Required with Twilio, because Twilio signs this exact URL.",
    ),
    # ---- Voice ------------------------------------------------------------
    # Calling guardrails are process-level safety settings: they stay in the
    # deployment environment (console_managed=False) so no web request can
    # enable calling, raise a cap or clear the kill switch.
    _key(
        "VOICE_CALLING_ENABLED",
        "Voice",
        "Master switch for AI voice calling. Calling stays off unless this is exactly true and the minute and spend caps below are set. Default off.",
        console_managed=False,
    ),
    _key(
        "VOICE_CALLING_KILL_SWITCH",
        "Voice",
        "Emergency stop for AI voice calling. When true, no call is placed or continued, whatever the other voice settings say. Default off.",
        console_managed=False,
    ),
    _key(
        "VOICE_CALLING_ORG_MINUTE_CAP",
        "Voice",
        "Hard cap on billed calling minutes per organization in the cap window. Required before calling can be enabled; there is no default.",
        console_managed=False,
    ),
    _key(
        "VOICE_CALLING_ORG_SPEND_CAP_INR",
        "Voice",
        "Hard cap on estimated calling spend per organization in the cap window, in rupees. Required before calling can be enabled; there is no default.",
        console_managed=False,
    ),
    _key(
        "VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR",
        "Voice",
        "Estimated all-in cost of one billed calling minute in rupees, used to price usage against the spend cap. Set it at or above the provider rate. Required before calling can be enabled.",
        console_managed=False,
    ),
    _key(
        "VOICE_CALLING_MAX_CALL_SECONDS",
        "Voice",
        "Maximum length of one call in seconds, enforced at the provider and reserved against the caps before dialing. Default 300.",
        console_managed=False,
    ),
    _key(
        "VOICE_CALLING_CAP_WINDOW_DAYS",
        "Voice",
        "Rolling window in days over which the per-organization minute and spend caps apply. Default 30.",
        console_managed=False,
    ),
    _key(
        "VOICE_HANDOFF_NUMBER",
        "Voice",
        "Phone number in E.164 form that live calls are transferred to when the caller asks for a person.",
    ),
    _key(
        "VOICE_SAY_VOICE",
        "Voice",
        "Twilio voice used for spoken prompts. Default alice.",
    ),
    _key(
        "ELEVENLABS_API_KEY",
        "Voice",
        "ElevenLabs API key for natural-sounding voice replies. Voice falls back to the Twilio voice when empty.",
        secret=True,
    ),
    _key(
        "ELEVENLABS_VOICE_ID",
        "Voice",
        "ElevenLabs voice identifier. ElevenLabs is used only when both this and the API key are set.",
    ),
    _key(
        "ELEVENLABS_MODEL_ID",
        "Voice",
        "ElevenLabs speech model. Default eleven_flash_v2_5.",
    ),
    # Streaming voice transport settings stay deployment-managed like the
    # calling guardrails: enabling them changes per-minute provider cost.
    _key(
        "VOICE_STREAMING_ENABLED",
        "Voice",
        "Streaming voice switch. When true and fully configured, calls use the low-latency streaming transport; otherwise they keep the standard flow. Default off.",
        console_managed=False,
    ),
    _key(
        "VOICE_STREAMING_LANGUAGE",
        "Voice",
        "Language for streaming voice transcription and speech. Default en-US.",
        console_managed=False,
    ),
    _key(
        "VOICE_STREAMING_TRANSCRIPTION_PROVIDER",
        "Voice",
        "Transcription provider for streaming voice: Deepgram or Google. Default Deepgram.",
        console_managed=False,
    ),
    _key(
        "VOICE_STREAMING_SPEECH_MODEL",
        "Voice",
        "Transcription model for streaming voice. Default flux-general-en.",
        console_managed=False,
    ),
    _key(
        "VOICE_STREAMING_EOT_THRESHOLD",
        "Voice",
        "End-of-turn confidence for streaming voice, between 0 and 1. Lower answers sooner but may cut callers off. Default 0.7.",
        console_managed=False,
    ),
    _key(
        "VOICE_STREAMING_INTERRUPT_SENSITIVITY",
        "Voice",
        "How readily caller speech interrupts the agent in streaming voice: low, medium or high. Default medium.",
        console_managed=False,
    ),
    _key(
        "VOICE_GATHER_SPEECH_TIMEOUT",
        "Voice",
        "Silence that ends a caller turn in the standard voice flow: auto, or whole seconds from 1 to 10. Default auto.",
        console_managed=False,
    ),
    _key(
        "ELEVENLABS_STABILITY",
        "Voice",
        "ElevenLabs voice stability, 0 to 1. Default 0.45; lower sounds more varied, higher more steady.",
    ),
    _key(
        "ELEVENLABS_SIMILARITY_BOOST",
        "Voice",
        "ElevenLabs similarity to the chosen voice, 0 to 1. Default 0.75.",
    ),
    _key(
        "ELEVENLABS_STYLE",
        "Voice",
        "ElevenLabs style exaggeration, 0 to 1. Default 0.15; higher can add synthesis latency.",
    ),
    _key(
        "ELEVENLABS_SPEED",
        "Voice",
        "ElevenLabs speaking speed, 0.7 to 1.2. Default 1.0.",
    ),
    _key(
        "ELEVENLABS_USE_SPEAKER_BOOST",
        "Voice",
        "ElevenLabs speaker boost on or off. Default on.",
    ),
    _key(
        "VOICE_REPLY_MAX_SENTENCES",
        "Voice",
        "Maximum sentences in one spoken reply, 1 to 3. Default 2.",
    ),
    _key(
        "VOICE_REPLY_MAX_CHARS",
        "Voice",
        "Maximum characters in one spoken reply, 80 to 600. Default 320.",
    ),
    _key(
        "VOICE_BACKCHANNEL_ENABLED",
        "Voice",
        "Add one short acknowledgement (for example Sure,) before spoken replies. Default off.",
    ),
    _key(
        "VOICE_BACKCHANNEL_PHRASES",
        "Voice",
        "Comma-separated acknowledgement phrases used when backchannel is enabled.",
    ),
    _key(
        "VOICE_PHRASE_CACHE_TTL_SECONDS",
        "Voice",
        "Seconds pre-rendered greeting and common-phrase audio is reused, 60 to 86400. Default 3600.",
    ),
    _key(
        "VOICE_PHRASE_CACHE_MAX_ENTRIES",
        "Voice",
        "Maximum pre-rendered phrase audio entries kept per process, 16 to 8192. Default 512.",
    ),
    # ---- Google -----------------------------------------------------------
    _key(
        "GOOGLE_CLIENT_ID",
        "Google",
        "OAuth client identifier for the Google Drive connection.",
    ),
    _key(
        "GOOGLE_CLIENT_SECRET",
        "Google",
        "OAuth client secret for the Google Drive connection.",
        secret=True,
    ),
    _key(
        "GOOGLE_REDIRECT_URI",
        "Google",
        "Address Google returns to after consent. Must match the Google console entry exactly.",
    ),
    # ---- Marketing email --------------------------------------------------
    _key(
        "EMAIL_INBOUND_SECRET",
        "Marketing email",
        "Shared secret the email provider sends with inbound email webhooks. Every inbound email is refused when this is empty.",
        secret=True,
    ),
    # ---- Widget -----------------------------------------------------------
    _key(
        "WIDGET_API_BASE",
        "Widget",
        "Address the embeddable chat widget calls for its API. Overrides the backend URL fallbacks.",
    ),
    _key(
        "WIDGET_CDN_BASE",
        "Widget",
        "Address the widget script is loaded from. Defaults to FRONTEND_URL.",
    ),
    _key(
        "WIDGET_IP_RATE_LIMIT_PER_MIN",
        "Widget",
        "Widget requests allowed per client IP each minute. Default 60.",
    ),
    # ---- Limits -----------------------------------------------------------
    _key(
        "ORAONE_FREE_ACCESS_ONLY",
        "Limits",
        "When true, every organisation is on free access and paid plans are not enforced. Default true.",
    ),
    _key(
        "AUTHZ_ENFORCE_SUBSCRIPTION",
        "Limits",
        "When true, subscription status blocks protected features. Unset or empty: on outside development-like environments (development, dev, local, test) and off in them; set false explicitly to disable.",
    ),
    _key(
        "AUTHZ_ENFORCE_QUOTAS",
        "Limits",
        "When true, usage quotas block requests once exceeded. Unset or empty: on outside development-like environments (development, dev, local, test) and off in them; set false explicitly to disable.",
    ),
    _key(
        "RATE_LIMIT_AUTH_PER_MINUTE",
        "Limits",
        "Sign-in and code requests allowed per client each minute. Default 10.",
    ),
    _key(
        "RATE_LIMIT_AI_PER_MINUTE",
        "Limits",
        "AI requests allowed per client each minute. Default 20.",
    ),
    _key(
        "RATE_LIMIT_WEBHOOK_PER_MINUTE",
        "Limits",
        "Webhook deliveries accepted each minute. Default 600.",
    ),
    _key(
        "RATE_LIMIT_API_PER_MINUTE",
        "Limits",
        "General API requests allowed per client each minute. Default 120.",
    ),
    _key(
        "RATE_LIMIT_EMAIL_CHANGE_PER_15_MINUTES",
        "Limits",
        "Email-change requests and verifications allowed per signed-in user each 15 minutes. Default 10.",
    ),
    _key(
        "WIDGET_PUBLIC_CONFIG_CACHE_TTL_SECONDS",
        "Widget",
        "Seconds the public widget loader config is cached in the shared cache. Default 30, clamped to 0-300; 0 disables the cache.",
    ),
    _key(
        "OWNER_ALERT_EMAIL_LIMIT_PER_HOUR",
        "Limits",
        "Lead and booking alert emails allowed per organisation per hour. Default 60; 0 disables the cap. In-app alerts and unanswered-question email are not capped.",
    ),
    _key(
        "WIDGET_SESSION_TTL_DAYS",
        "Widget",
        "Days a widget visitor session stays valid without activity. Default 30, clamped to 1-365.",
    ),
    _key(
        "CONVERSATION_SHARE_TTL_DAYS",
        "Limits",
        "Days a conversation share link stays valid after creation. Default 30, clamped to 1-365.",
    ),
    _key(
        "WIDGET_DAILY_AI_MESSAGE_CAP",
        "Limits",
        "AI messages one widget may answer per day. Default 100; a widget setting overrides this value, and -1 disables this per-widget cap while organisation caps still apply.",
    ),
    _key(
        "AI_DAILY_MESSAGE_CAP",
        "Limits",
        "Default AI messages per organisation per day for plans that do not set their own limit. Default 100.",
    ),
    _key(
        "AI_MONTHLY_TOKEN_CAP",
        "Limits",
        "Default AI tokens per organisation per month for plans that do not set their own limit. Default 250000.",
    ),
    _key(
        "AI_DAILY_TOKEN_CAP",
        "Limits",
        "Default AI tokens per organisation per day for plans that do not set their own limit. Default 500000, never above the monthly allowance.",
    ),
    _key(
        "AI_DAILY_USD_CAP",
        "Limits",
        "Default AI spend cap per organisation per day, in US dollars. Default 1.",
    ),
    _key(
        "AI_MONTHLY_USD_CAP",
        "Limits",
        "Default AI spend cap per organisation per month, in US dollars. Default 5.",
    ),
    _key(
        "AI_PLATFORM_DAILY_CALLS",
        "Limits",
        "AI calls per day allowed for operator tools that belong to no organisation. Default 50.",
    ),
    _key(
        "AI_PLATFORM_DAILY_TOKENS",
        "Limits",
        "Estimated AI tokens per day allowed for operator tools that belong to no organisation. Default 200000.",
    ),
)

BY_NAME: dict[str, ConfigKey] = {key.name: key for key in REGISTRY}

if len(BY_NAME) != len(REGISTRY):  # pragma: no cover - guards against typos
    raise RuntimeError("config_registry contains duplicate key names")


def runtime_environment(raw: Optional[str]) -> str:
    """Map the ENVIRONMENT value of this process to ``local`` or ``production``."""
    value = (raw or "").strip().lower()
    # Fail closed: only an explicit development-like value maps to local;
    # unset/unknown/staging/production all map to production.
    if value in {"development", "dev", "local", "test"}:
        return LOCAL
    return PRODUCTION


def mask_secret(value: Optional[str]) -> Optional[str]:
    """Return the masked tail of a secret, at most four characters.

    Returns ``None`` when the value is empty or too short to show a tail
    safely. The full value never leaves this function.
    """
    if not value or len(value) < _MIN_LENGTH_FOR_TAIL:
        return None
    return value[-_TAIL_LENGTH:]
