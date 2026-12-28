"""Transactional email service.

Renders the branded templates under ``app/emails/templates`` (HTML body in
the shared ``_base.html`` shell, plus a hand-written plain-text twin for
every template). Mail goes through Resend when ``RESEND_API_KEY`` is set,
with SMTP as the fallback; both transports carry the HTML and text parts.
Delivery is best-effort: when neither provider is configured the email is
logged as not sent and the call returns ``False``, so callers never crash
because mail is not configured, and nothing is reported as delivered.

The renderer is dependency-free. Templates use ``{{ name }}`` placeholders.
HTML values are always escaped; plain-text values have line breaks collapsed
(except free-text fields) so a visitor-supplied name cannot forge extra
lines in the text part. Every template is registered in
:data:`TEMPLATE_SPECS` with its required context keys and the footer reason
shown to the recipient; rendering an unknown template or missing a required
key fails loudly instead of sending a half-empty email.

Design: the approved Stitch theme (deep teal ``#0F5C54``, marigold
``#E8A33D``, canvas ``#FAF7F2``, charcoal ``#1C2420``) as table-based,
inline-styled HTML with a responsive breakpoint, ``prefers-color-scheme``
dark overrides, Outlook (MSO/VML) fallbacks and AA-contrast text. All links
are absolute, built from ``FRONTEND_URL`` (default ``https://oraone.in``).
"""

from __future__ import annotations

import hashlib
import html
import logging
import os
import re
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from app.core.config import settings
from app.core.log_redaction import redact_email
from app.services import resend_client

log = logging.getLogger("app.email")

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "emails" / "templates"
_TOKEN_RE = re.compile(r"{{\s*(\w+)\s*}}")

#: Production site. Email links must be absolute; a localhost default would
#: ship broken links whenever FRONTEND_URL is unset, so default to the live
#: domain and only honour an explicit http(s) FRONTEND_URL.
DEFAULT_APP_URL = "https://oraone.in"
SUPPORT_EMAIL = "founder@oraone.in"


@dataclass(frozen=True)
class TemplateSpec:
    """One registered email template: required context + footer reason."""

    required: tuple[str, ...]
    footer_reason: str


_ACCOUNT_REASON = (
    "You're receiving this email because you have an OraOne account. "
    "This is a transactional message about your account."
)
_WORKSPACE_REASON = (
    "You're receiving this email because you're an owner or admin of an "
    "OraOne workspace."
)

#: Registry of every sendable template. ``render``/``render_text`` refuse
#: anything not listed here, and require every listed context key, so a new
#: template cannot ship without its text twin, footer reason and tests.
TEMPLATE_SPECS: dict[str, TemplateSpec] = {
    "login_otp.html": TemplateSpec(
        ("code", "expires_in"),
        "You're receiving this email because a sign-in code was requested "
        "for this address on OraOne.",
    ),
    "email_change_otp.html": TemplateSpec(
        ("code", "expires_in"),
        "You're receiving this email because an OraOne account asked to "
        "change its email address to this one.",
    ),
    "channel_verification.html": TemplateSpec(
        ("code", "expires_in"),
        "You're receiving this email because this address was added to an "
        "OraOne assistant and needs verification.",
    ),
    "welcome.html": TemplateSpec(
        ("greeting", "workspace_line", "cta_url"), _ACCOUNT_REASON
    ),
    "team_invite.html": TemplateSpec(
        ("org_name", "inviter_name", "role", "cta_url", "expires_in"),
        "You're receiving this email because someone invited this address "
        "to join their OraOne workspace.",
    ),
    "security_alert.html": TemplateSpec(
        ("event", "detail", "account_email", "when_line", "where_line", "cta_url"),
        _ACCOUNT_REASON,
    ),
    "billing_notice.html": TemplateSpec(
        ("heading", "detail", "org_name", "plan_name", "status_line", "cta_url"),
        _WORKSPACE_REASON,
    ),
    "lead_alert.html": TemplateSpec(
        ("source", "contact", "message"), _WORKSPACE_REASON
    ),
    "contact_alert.html": TemplateSpec(
        ("type", "contact", "message"),
        "You're receiving this email because this inbox is configured for "
        "OraOne website enquiries.",
    ),
    "booking_alert.html": TemplateSpec(
        (
            "eyebrow",
            "heading",
            "intro",
            "service",
            "preferred",
            "status_line",
            "contact",
            "notes",
        ),
        _WORKSPACE_REASON,
    ),
    "escalation_alert.html": TemplateSpec(
        ("channel", "question", "contact"), _WORKSPACE_REASON
    ),
    "daily_report.html": TemplateSpec(
        (
            "business_name",
            "date",
            "summary",
            "conversations",
            "answers_sent",
            "qualified_conversations",
            "leads_captured",
            "needs_person",
            "open_needs_person",
        ),
        "You're receiving this email because daily results are switched on "
        "for your OraOne workspace.",
    ),
    "newsletter_confirm.html": TemplateSpec(
        ("confirm_url", "unsubscribe_url", "expires_in"),
        "You're receiving this email because this address asked to join "
        "the OraOne newsletter.",
    ),
    "workflow_message.html": TemplateSpec(
        ("message",),
        "You're receiving this email from a business that uses OraOne to "
        "reply to its customers.",
    ),
}

#: Free-text fields allowed to keep their line breaks in the text part.
_TEXT_MULTILINE_KEYS = frozenset({"message", "question", "notes", "detail"})


def _app_url() -> str:
    raw = os.environ.get("FRONTEND_URL", "").strip().rstrip("/")
    if raw:
        parsed = urlparse(raw)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return raw
    return DEFAULT_APP_URL


def _safe_url(value: str, fallback: str) -> str:
    """Return ``value`` only if it is an absolute http(s) URL.

    Escaping alone cannot stop a ``javascript:`` or ``data:`` href, so CTA
    URLs from callers are validated before they reach a template.
    """
    candidate = (value or "").strip()
    parsed = urlparse(candidate)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return candidate
    return fallback


def _smtp_config() -> dict | None:
    host = os.environ.get("SMTP_HOST")
    if not host:
        return None
    return {
        "host": host,
        "port": int(os.environ.get("SMTP_PORT", "465")),
        "user": os.environ.get("SMTP_USER"),
        "password": os.environ.get("SMTP_PASSWORD"),
        "from": os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER"),
        "use_ssl": os.environ.get("SMTP_USE_SSL", "true").lower() != "false",
        # STARTTLS upgrade on a plain connection. On by default; set
        # SMTP_USE_STARTTLS=false only for a local capture server that does
        # not offer it (for example Mailpit in CI), never for a real relay.
        "use_starttls": os.environ.get("SMTP_USE_STARTTLS", "true").lower() != "false",
    }


def delivery_configured() -> bool:
    """True when a mail provider is configured, so mail can actually leave."""
    return bool(settings.resend_api_key) or _smtp_config() is not None


def _send_via_smtp(
    *, to: str, subject: str, html_body: str, cfg: dict, text_body: str = ""
) -> bool:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = cfg["from"]
    msg["To"] = to
    # Text part first, HTML second: clients render the last part they
    # understand, and text-only clients get a real message, not markup.
    if text_body:
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    server: smtplib.SMTP
    if cfg["use_ssl"]:
        server = smtplib.SMTP_SSL(
            cfg["host"], cfg["port"], context=ssl.create_default_context(), timeout=15
        )
    else:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
    try:
        if not cfg["use_ssl"] and cfg.get("use_starttls", True):
            server.starttls(context=ssl.create_default_context())
        if cfg["user"] and cfg["password"]:
            server.login(cfg["user"], cfg["password"])
        server.sendmail(cfg["from"], [to], msg.as_string())
    finally:
        server.quit()
    return True


@lru_cache(maxsize=64)
def _load(name: str) -> str:
    path = _TEMPLATE_DIR / name
    return path.read_text(encoding="utf-8")


def _spec(template_name: str, context: dict) -> TemplateSpec:
    spec = TEMPLATE_SPECS.get(template_name)
    if spec is None:
        raise ValueError(f"unknown email template: {template_name!r}")
    # A forgotten key is a programming error; an empty string is data the
    # caller chose to send (for example a lead with no message), so only
    # absent/None values fail.
    missing = [key for key in spec.required if context.get(key) is None]
    if missing:
        raise ValueError(
            f"email template {template_name!r} missing context: " + ", ".join(missing)
        )
    return spec


def _base_context(
    template_name: str, subject: str, context: dict, preheader: str
) -> dict:
    spec = _spec(template_name, context)
    merged = {
        "subject": subject,
        "preheader": preheader or subject,
        "year": datetime.now(timezone.utc).year,
        "app_url": _app_url(),
        "footer_reason": spec.footer_reason,
        **context,
    }
    # Screen readers should hear the code digit by digit, not as a number.
    if "code" in merged and "code_spaced" not in merged:
        merged["code_spaced"] = " ".join(str(merged["code"]))
    return merged


def _substitute(template: str, context: dict) -> str:
    """Replace ``{{ key }}`` tokens with HTML-escaped values from ``context``."""

    def repl(match: re.Match) -> str:
        key = match.group(1)
        value = context.get(key, "")
        return html.escape(str(value), quote=True)

    return _TOKEN_RE.sub(repl, template)


def render(
    template_name: str, subject: str, context: dict, *, preheader: str = ""
) -> str:
    """Render a body template inside the shared base layout. Returns full HTML."""
    base_ctx = _base_context(template_name, subject, context, preheader)
    body = _substitute(_load(template_name), base_ctx)
    shell = _substitute(_load("_base.html"), base_ctx)
    return shell.replace("__CONTENT__", body)


def _substitute_text(template: str, context: dict) -> str:
    """Replace ``{{ key }}`` tokens for the plain-text part.

    No HTML escaping (it is not HTML), but line breaks in single-line
    fields are collapsed so visitor text cannot forge extra lines.
    """

    def repl(match: re.Match) -> str:
        key = match.group(1)
        value = str(context.get(key, ""))
        if key not in _TEXT_MULTILINE_KEYS:
            value = " ".join(value.split())
        return value

    return _TOKEN_RE.sub(repl, template)


def render_text(
    template_name: str, subject: str, context: dict, *, preheader: str = ""
) -> str:
    """Render the hand-written plain-text twin of a template.

    Every registered template has a ``.txt`` twin with the same tokens, so
    text-only clients get the same content and the same links as HTML.
    """
    base_ctx = _base_context(template_name, subject, context, preheader)
    text_name = template_name.removesuffix(".html") + ".txt"
    body = _substitute_text(_load(text_name), base_ctx).strip()
    footer = (
        f"\n\n--\n{base_ctx['footer_reason']}\n"
        f"OraOne - AI chat for your website: {base_ctx['app_url']}\n"
        f"Help: {base_ctx['app_url']}/help - Questions: {SUPPORT_EMAIL}\n"
    )
    return body + footer


def _html_to_text(html_body: str) -> str:
    """Fallback text part derived from HTML, keeping link targets.

    Only used if a text twin cannot be rendered; registered templates
    always have one. Links become ``label (url)`` so calls to action
    survive in text-only clients.
    """
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", html_body)
    text = re.sub(
        r'(?is)<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        lambda m: f"{re.sub(r'<[^>]+>', '', m.group(2)).strip()} ({m.group(1)})",
        text,
    )
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|h1|h2|tr|table|div)>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _text_part(
    template: str, subject: str, context: dict, preheader: str, html_body: str
) -> str:
    try:
        return render_text(template, subject, context, preheader=preheader)
    except Exception:  # noqa: BLE001 - never lose the email over its text twin
        log.warning("email_text_twin_failed template=%r", template)
        return _html_to_text(html_body)


def send_email(
    *,
    to: str,
    subject: str,
    template: str,
    context: dict,
    preheader: str = "",
    idempotency_key: str | None = None,
    allow_resend: bool = True,
) -> bool:
    """Render and send an email. Returns True if handed off to a provider, else False.

    Resend is primary when configured; SMTP is the fallback. Never raises on
    delivery failure — logs and returns False so callers can fire-and-forget
    notifications without guarding every call site. ``idempotency_key``
    lets a caller that retries (worker alerts) avoid a duplicate Resend
    send; without one each call is a distinct message. A malformed template
    or context raises before anything is sent: that is a programming error,
    not a delivery failure, and must not be silently swallowed.
    """
    html_body = render(template, subject, context, preheader=preheader)
    text_body = _text_part(template, subject, context, preheader, html_body)

    if allow_resend and settings.resend_api_key:
        try:
            sent = resend_client.send(
                api_key=settings.resend_api_key,
                from_address=settings.resend_from,
                to=to,
                subject=subject,
                html=html_body,
                text=text_body,
                idempotency_key=idempotency_key or uuid.uuid4().hex,
            )
        except Exception as exc:  # noqa: BLE001 - fall through to SMTP
            log.warning(
                "resend send failed -> to=%s template=%r error_type=%s",
                redact_email(to),
                template,
                type(exc).__name__,
            )
            sent = False
        if sent:
            log.info(
                "email sent via Resend -> to=%s template=%r",
                redact_email(to),
                template,
            )
            return True
        log.warning("email_resend_failed_falling_back_to_smtp template=%r", template)

    smtp_cfg = _smtp_config()
    if smtp_cfg:
        try:
            _send_via_smtp(
                to=to,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                cfg=smtp_cfg,
            )
            log.info(
                "email sent via SMTP (%s) → to=%s template=%r",
                smtp_cfg["host"],
                redact_email(to),
                template,
            )
            return True
        except Exception as exc:  # pragma: no cover - network/credential dependent
            log.warning(
                "SMTP send failed → to=%s template=%r error_type=%s",
                redact_email(to),
                template,
                type(exc).__name__,
            )

    log.info(
        "email (no mail provider configured) -> to=%s template=%r [not sent]",
        redact_email(to),
        template,
    )
    return False


# ── typed convenience wrappers (one per template) ──────────────────────────


#: Sign-in codes expire after this long. Keep in step with ``auth_service``.
LOGIN_OTP_EXPIRES_IN = "5 minutes"


def _send_code_email(
    to: str,
    *,
    template: str,
    subject: str,
    preheader: str,
    code: str,
    expires_in: str,
    idempotency_prefix: str,
) -> bool:
    """Shared one-time-code delivery: Resend primary, SMTP fallback.

    Returns True only when a provider accepted the message. The same
    recipient and code always map to the same idempotency key, so a retried
    request cannot send a second copy of an identical code. Synchronous:
    async callers must run it off the event loop (``asyncio.to_thread``).
    """
    context = {"code": code, "expires_in": expires_in}
    if settings.resend_api_key:
        html_body = render(template, subject, context, preheader=preheader)
        if resend_client.send(
            api_key=settings.resend_api_key,
            from_address=settings.resend_from,
            to=to,
            subject=subject,
            html=html_body,
            text=render_text(template, subject, context, preheader=preheader),
            idempotency_key=hashlib.sha256(
                f"{idempotency_prefix}|{to}|{code}".encode()
            ).hexdigest(),
        ):
            return True
        log.warning("%s_resend_failed_falling_back_to_smtp", idempotency_prefix)
    return send_email(
        to=to,
        subject=subject,
        template=template,
        preheader=preheader,
        context=context,
        allow_resend=False,
    )


def send_login_otp(
    to: str, *, code: str, expires_in: str = LOGIN_OTP_EXPIRES_IN
) -> bool:
    """Email a sign-in code. Resend is primary; SMTP is the fallback.

    Returns True only when a provider accepted the message. The caller
    treats False as "no code was delivered". Synchronous: async callers
    must run it off the event loop (``asyncio.to_thread``).
    """
    return _send_code_email(
        to,
        template="login_otp.html",
        subject=f"{code} is your OraOne sign-in code",
        preheader="Enter this code to finish signing in.",
        code=code,
        expires_in=expires_in,
        idempotency_prefix="login-otp",
    )


def send_email_change_otp(
    to: str, *, code: str, expires_in: str = LOGIN_OTP_EXPIRES_IN
) -> bool:
    """Email an email-change confirmation code to the new address.

    Same delivery contract as :func:`send_login_otp`: Resend primary, SMTP
    fallback, True only when a provider accepted the message. Synchronous:
    async callers must run it off the event loop (``asyncio.to_thread``).
    """
    return _send_code_email(
        to,
        template="email_change_otp.html",
        subject=f"{code} is your OraOne email change code",
        preheader="Enter this code to confirm your new email address.",
        code=code,
        expires_in=expires_in,
        idempotency_prefix="email-change-otp",
    )


def send_channel_verification_code(
    to: str, *, code: str, expires_in: str = "72 hours"
) -> bool:
    """Email a channel-ownership verification code to the claimed inbox.

    Same delivery contract as :func:`send_login_otp`. Synchronous: async
    callers must run it off the event loop (``asyncio.to_thread``).
    """
    return _send_code_email(
        to,
        template="channel_verification.html",
        subject=f"{code} is your OraOne channel verification code",
        preheader="Enter this code in OraOne to verify this inbox.",
        code=code,
        expires_in=expires_in,
        idempotency_prefix="channel-verification",
    )


def send_welcome(to: str, *, name: str = "", workspace_name: str = "") -> bool:
    """Welcome a new account and point at the first setup steps.

    Template and wrapper only for now: no account-creation flow sends this
    yet, so nothing calls it in production. Wire it where the first
    workspace is created, once, per account.
    """
    clean_name = " ".join(name.split())
    greeting = f"Welcome to OraOne, {clean_name}" if clean_name else "Welcome to OraOne"
    clean_workspace = " ".join(workspace_name.split())
    workspace_line = (
        f"Your workspace, {clean_workspace}, is ready."
        if clean_workspace
        else "Your workspace is ready."
    )
    return send_email(
        to=to,
        subject="Welcome to OraOne - set up your AI chat assistant",
        template="welcome.html",
        preheader="Three steps to your first captured lead. Free beta, "
        "no payment details needed.",
        context={
            "greeting": greeting,
            "workspace_line": workspace_line,
            "cta_url": f"{_app_url()}/studio/getting-started",
        },
    )


def send_team_invite(
    to: str,
    *,
    org_name: str,
    inviter_name: str,
    role: str,
    accept_url: str,
    expires_in: str = "7 days",
) -> bool:
    return send_email(
        to=to,
        subject=f"You're invited to join {org_name} on OraOne",
        template="team_invite.html",
        preheader=f"{inviter_name} invited you as {role}.",
        context={
            "org_name": org_name,
            "inviter_name": inviter_name,
            "role": role,
            "cta_url": _safe_url(accept_url, f"{_app_url()}/auth/sign-in"),
            "expires_in": expires_in,
        },
    )


def send_security_alert(
    to: str,
    *,
    event: str,
    detail: str,
    account_email: str,
    when_line: str = "Just now",
    where_line: str = "Not recorded",
    action_url: str = "",
) -> bool:
    """Alert an account holder about a security-relevant event.

    Template and wrapper only for now: no sign-in/session flow sends this
    yet. Callers must pass facts they actually recorded (``when_line`` /
    ``where_line``); the defaults say plainly when nothing was recorded
    rather than inventing a device or location.
    """
    return send_email(
        to=to,
        subject=f"OraOne security alert: {event}",
        template="security_alert.html",
        preheader=detail,
        context={
            "event": event,
            "detail": detail,
            "account_email": account_email,
            "when_line": when_line,
            "where_line": where_line,
            "cta_url": _safe_url(action_url, f"{_app_url()}/studio/account"),
        },
    )


def send_billing_notice(
    to: str,
    *,
    org_name: str,
    heading: str = "Your OraOne workspace is on the free beta",
    detail: str = (
        "Billing is not switched on yet, so no payment has been taken and "
        "nothing is due. Your workspace keeps full free-beta access, and we "
        "will tell you well before anything changes."
    ),
    plan_name: str = "Free beta",
    status_line: str = "No payment due",
    action_url: str = "",
) -> bool:
    """Send a billing notice that never invents a charge.

    Template and wrapper only for now: paid billing is off, so the default
    copy states the free-beta position honestly. A future billing flow
    must pass the real plan, status and detail from its own records; this
    wrapper must never be used to imply a payment happened when it did not.
    """
    return send_email(
        to=to,
        subject=f"OraOne billing: {heading}",
        template="billing_notice.html",
        preheader=detail,
        context={
            "heading": heading,
            "detail": detail,
            "org_name": org_name,
            "plan_name": plan_name,
            "status_line": status_line,
            "cta_url": _safe_url(action_url, f"{_app_url()}/studio/billing"),
        },
    )
