"""Premium transactional email templates: rendering, safety and honesty.

Every registered template must render branded HTML plus a hand-written
plain-text twin, with escaped values, absolute oraone.in links, dark-mode
and mobile support, and production wording. The welcome, security-alert
and billing templates have wrappers but no sending flow yet; these tests
pin their copy so billing can never imply a payment that did not happen.
"""

from __future__ import annotations

import email
import html
import re
from pathlib import Path

import pytest

from app.core.config import settings
from app.services import email_service

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "app" / "emails" / "templates"

HOSTILE = '<script>alert("x")</script>'

SAMPLES: dict[str, dict] = {
    "login_otp.html": {"code": "482913", "expires_in": "5 minutes"},
    "email_change_otp.html": {"code": "482913", "expires_in": "5 minutes"},
    "channel_verification.html": {"code": "482913", "expires_in": "72 hours"},
    "welcome.html": {
        "greeting": "Welcome to OraOne, Asha",
        "workspace_line": "Your workspace, Bright Dental, is ready.",
        "cta_url": "https://oraone.in/studio/getting-started",
    },
    "team_invite.html": {
        "org_name": "Bright Dental",
        "inviter_name": "Asha Rao",
        "role": "admin",
        "cta_url": "https://oraone.in/auth/invitation?token=sample",
        "expires_in": "7 days",
    },
    "security_alert.html": {
        "event": "New sign-in to your account",
        "detail": "A sign-in code for your account was just used.",
        "account_email": "owner@example.com",
        "when_line": "28 Dec 2026, 09:15 IST",
        "where_line": "Not recorded",
        "cta_url": "https://oraone.in/studio/account",
    },
    "billing_notice.html": {
        "heading": "Your OraOne workspace is on the free beta",
        "detail": "Billing is not switched on yet, so no payment has been "
        "taken and nothing is due.",
        "org_name": "Bright Dental",
        "plan_name": "Free beta",
        "status_line": "No payment due",
        "cta_url": "https://oraone.in/studio/billing",
    },
    "lead_alert.html": {
        "source": "website chat",
        "contact": "Ravi Kumar / ravi@example.com / +91 90000 00000",
        "message": "Please share pricing for teeth cleaning.",
    },
    "contact_alert.html": {
        "type": "sales",
        "contact": "Ravi Kumar / ravi@example.com",
        "message": "We want OraOne on our clinic website.",
    },
    "booking_alert.html": {
        "eyebrow": "Booking request",
        "heading": "New booking request",
        "intro": "A visitor asked to book through your website.",
        "service": "Teeth cleaning",
        "preferred": "Tomorrow evening",
        "status_line": "Requested - not confirmed yet",
        "contact": "ravi@example.com",
        "notes": "First visit.",
    },
    "escalation_alert.html": {
        "channel": "website chat",
        "question": "Do you treat children on Sundays?",
        "contact": "ravi@example.com",
    },
    "daily_report.html": {
        "business_name": "Bright Dental",
        "date": "27 Dec 2026",
        "summary": "12 conversations, 3 leads captured.",
        "conversations": 12,
        "answers_sent": 30,
        "qualified_conversations": 5,
        "leads_captured": 3,
        "needs_person": 1,
        "open_needs_person": 1,
    },
    "newsletter_confirm.html": {
        "confirm_url": "https://oraone.in/api/newsletter/confirm?token=sample",
        "unsubscribe_url": "https://oraone.in/api/newsletter/unsubscribe?token=sample",
        "expires_in": "48 hours",
    },
    "workflow_message.html": {"message": "Thanks for reaching out.\nWe reply soon."},
}

EXPECTED_SNIPPET = {
    "login_otp.html": "Enter this code to sign in",
    "email_change_otp.html": "Confirm your new email address",
    "channel_verification.html": "Prove you control this inbox",
    "welcome.html": "Set up your assistant",
    "team_invite.html": "Accept invitation",
    "security_alert.html": "Review account security",
    "billing_notice.html": "No payment due",
    "lead_alert.html": "View leads",
    "contact_alert.html": "enquiry arrived",
    "booking_alert.html": "View booking requests",
    "escalation_alert.html": "View escalations",
    "daily_report.html": "Daily results",
    "newsletter_confirm.html": "Confirm subscription",
    "workflow_message.html": "Thanks for reaching out.",
}


@pytest.fixture(autouse=True)
def _production_links(monkeypatch):
    monkeypatch.delenv("FRONTEND_URL", raising=False)


def _render(name: str) -> tuple[str, str]:
    context = dict(SAMPLES[name])
    subject = f"Sample subject for {name}"
    return (
        email_service.render(name, subject, context, preheader="Preview text"),
        email_service.render_text(name, subject, context, preheader="Preview text"),
    )


# ── registry completeness ──────────────────────────────────────────────────


def test_registry_matches_template_files_on_disk():
    html_files = {p.name for p in TEMPLATE_DIR.glob("*.html")} - {"_base.html"}
    text_files = {p.name for p in TEMPLATE_DIR.glob("*.txt")}
    assert html_files == set(email_service.TEMPLATE_SPECS)
    assert text_files == {name.removesuffix(".html") + ".txt" for name in html_files}
    assert set(SAMPLES) == html_files


def test_unknown_template_and_missing_context_fail_loudly():
    with pytest.raises(ValueError, match="unknown email template"):
        email_service.render("nope.html", "Hi", {})
    with pytest.raises(ValueError, match="missing context"):
        email_service.render("lead_alert.html", "Hi", {"source": "chat"})
    with pytest.raises(ValueError, match="missing context"):
        email_service.render_text(
            "lead_alert.html", "Hi", {"source": "chat", "contact": None, "message": "x"}
        )
    # An empty string is caller data (a lead with no message), not an error.
    assert email_service.render(
        "lead_alert.html", "Hi", {"source": "chat", "contact": "Ravi", "message": ""}
    )


# ── every template renders premium, complete HTML + text ──────────────────


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_template_renders_branded_html_and_text(name):
    html_body, text_body = _render(name)

    # Fully substituted, inside the shared shell.
    assert "{{" not in html_body and "}}" not in html_body
    assert "{{" not in text_body and "}}" not in text_body
    assert "__CONTENT__" not in html_body
    assert EXPECTED_SNIPPET[name] in html_body
    assert "OraOne" in html_body and "OraOne" in text_body

    # Approved Stitch palette; the old blue/indigo gradient theme is gone.
    assert "#0F5C54" in html_body  # deep teal
    assert "#E8A33D" in html_body  # marigold accent
    assert "#FAF7F2" in html_body  # canvas
    for stale in ("#2563EB", "#4F46E5", "linear-gradient", "#94A3B8"):
        assert stale not in html_body

    # Mobile, dark mode and Outlook support in the shell.
    assert 'name="color-scheme" content="light dark"' in html_body
    assert "prefers-color-scheme: dark" in html_body
    assert "max-width: 620px" in html_body
    assert 'role="presentation"' in html_body
    assert 'lang="en"' in html_body

    # Absolute production links only; no broken legacy routes or assets.
    for href in re.findall(r'href="([^"]+)"', html_body):
        assert href.startswith(("https://oraone.in", "mailto:")), href
    for broken in (
        "localhost",
        "/documentation",
        "/data-deletion",
        "/assets/oraone-app-icon.png",
    ):
        assert broken not in html_body
    assert "https://oraone.in/favicon.png" in html_body

    # The recipient is told why they got this email, in both parts.
    reason = email_service.TEMPLATE_SPECS[name].footer_reason
    assert html.escape(reason, quote=True) in html_body
    assert reason in text_body


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_template_text_twin_keeps_links_and_key_content(name):
    _, text_body = _render(name)
    for key, value in SAMPLES[name].items():
        if key.endswith("_url"):
            assert str(value) in text_body, f"{name} text twin lost {key}"
    assert "https://oraone.in/help" in text_body


def test_templates_have_no_owner_name_or_nonproduction_wording():
    for path in TEMPLATE_DIR.iterdir():
        content = path.read_text(encoding="utf-8").lower()
        assert "varun" not in content, path.name
        for banned in ("lorem", "ai-generated", "demo data", "sample data"):
            assert banned not in content, (path.name, banned)


# ── escaping and injection safety ──────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_template_escapes_hostile_values(name):
    context = {
        key: (HOSTILE if isinstance(value, str) else value)
        for key, value in SAMPLES[name].items()
    }
    # URLs keep a hostile-but-valid shape so href escaping is exercised.
    for key in list(context):
        if key.endswith("_url"):
            context[key] = 'https://oraone.in/x?q="><script>alert(1)</script>'
    html_body = email_service.render(name, HOSTILE, context)
    assert "<script>alert" not in html_body
    assert "&lt;script&gt;" in html_body


def test_text_twin_collapses_forged_lines_but_keeps_message_breaks():
    text_body = email_service.render_text(
        "lead_alert.html",
        "New lead",
        {
            "source": "chat\nForged: paid in full",
            "contact": "Ravi\nAdmin: yes",
            "message": "Line one\nLine two",
        },
    )
    assert "chat Forged: paid in full" in text_body
    assert "\nForged:" not in text_body
    assert "Line one\nLine two" in text_body


def test_safe_url_rejects_script_and_relative_urls():
    fallback = "https://oraone.in/auth/sign-in"
    assert email_service._safe_url("javascript:alert(1)", fallback) == fallback
    assert email_service._safe_url("data:text/html,hi", fallback) == fallback
    assert email_service._safe_url("/studio", fallback) == fallback
    assert email_service._safe_url("", fallback) == fallback
    good = "https://oraone.in/auth/invitation?token=abc"
    assert email_service._safe_url(good, fallback) == good


def test_app_url_defaults_to_production_and_validates_env(monkeypatch):
    assert email_service._app_url() == "https://oraone.in"
    monkeypatch.setenv("FRONTEND_URL", "not a url")
    assert email_service._app_url() == "https://oraone.in"
    monkeypatch.setenv("FRONTEND_URL", "https://staging.example.com/")
    assert email_service._app_url() == "https://staging.example.com"


def test_html_to_text_fallback_keeps_link_targets():
    text = email_service._html_to_text(
        '<p>Open <a href="https://oraone.in/studio/leads">your leads</a> now.</p>'
    )
    assert "your leads (https://oraone.in/studio/leads)" in text


# ── code emails ────────────────────────────────────────────────────────────


def test_login_otp_html_and_text_are_accessible_and_consistent():
    html_body, text_body = _render("login_otp.html")
    assert 'aria-label="Code 4 8 2 9 1 3"' in html_body
    assert "Expires in 5 minutes" in html_body
    assert text_body.startswith("Your OraOne sign-in code is 482913.")
    assert "never ask for this code" in html_body
    assert "never ask for this code" in text_body


def test_code_wrappers_send_branded_html_and_text_via_resend(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "resend_api_key", "test-key")
    monkeypatch.setattr(
        email_service.resend_client,
        "send",
        lambda **kwargs: sent.append(kwargs) or True,
    )
    assert email_service.send_login_otp("person@example.com", code="482913") is True
    assert (
        email_service.send_channel_verification_code("inbox@example.com", code="112233")
        is True
    )
    assert sent[0]["subject"] == "482913 is your OraOne sign-in code"
    assert sent[1]["subject"] == "112233 is your OraOne channel verification code"
    for call in sent:
        assert "#0F5C54" in call["html"]
        assert "https://oraone.in" in call["html"]
        assert call["text"].startswith("Your OraOne")
    # Same recipient + code -> same idempotency key on retry.
    assert email_service.send_login_otp("person@example.com", code="482913") is True
    assert sent[2]["idempotency_key"] == sent[0]["idempotency_key"]


# ── welcome / security / billing wrappers (no flow wired yet) ─────────────


def _capture_send_email(monkeypatch):
    calls = []
    monkeypatch.setattr(
        email_service,
        "send_email",
        lambda **kwargs: calls.append(kwargs) or True,
    )
    return calls


def test_welcome_wrapper_personalises_and_stays_honest(monkeypatch):
    calls = _capture_send_email(monkeypatch)
    assert email_service.send_welcome(
        "asha@example.com", name="Asha", workspace_name="Bright Dental"
    )
    assert email_service.send_welcome("asha@example.com")
    first, second = calls
    assert first["template"] == "welcome.html"
    assert first["context"]["greeting"] == "Welcome to OraOne, Asha"
    assert "Bright Dental" in first["context"]["workspace_line"]
    assert first["context"]["cta_url"] == "https://oraone.in/studio/getting-started"
    assert second["context"]["greeting"] == "Welcome to OraOne"

    html_body, text_body = _render("welcome.html")
    assert "free beta" in html_body.lower()
    assert "no payment details" in html_body.lower()
    assert "passwordless" in text_body.lower()


def test_security_alert_wrapper_never_invents_device_or_location(monkeypatch):
    calls = _capture_send_email(monkeypatch)
    assert email_service.send_security_alert(
        "owner@example.com",
        event="New sign-in to your account",
        detail="A sign-in code for your account was just used.",
        account_email="owner@example.com",
        action_url="javascript:alert(1)",
    )
    context = calls[0]["context"]
    assert context["when_line"] == "Just now"
    assert context["where_line"] == "Not recorded"
    assert context["cta_url"] == "https://oraone.in/studio/account"


def test_billing_notice_defaults_state_free_beta_no_fake_payment(monkeypatch):
    calls = _capture_send_email(monkeypatch)
    assert email_service.send_billing_notice(
        "owner@example.com", org_name="Bright Dental"
    )
    context = calls[0]["context"]
    assert context["plan_name"] == "Free beta"
    assert context["status_line"] == "No payment due"
    assert "no payment has been taken" in context["detail"]
    assert "nothing is due" in context["detail"]
    assert context["cta_url"] == "https://oraone.in/studio/billing"

    html_body, text_body = _render("billing_notice.html")
    for body in (html_body, text_body):
        assert "No payment due" in body
        assert "free beta" in body.lower()
        # No invented amounts, currencies or receipts.
        assert not re.search(r"[₹$€£]\s?\d", body)
        assert "receipt" not in body.lower()
        assert "payment successful" not in body.lower()


def test_team_invite_wrapper_rejects_unsafe_accept_url(monkeypatch):
    calls = _capture_send_email(monkeypatch)
    assert email_service.send_team_invite(
        "teammate@example.com",
        org_name="Bright Dental",
        inviter_name="Asha",
        role="admin",
        accept_url="javascript:alert(1)",
    )
    assert calls[0]["context"]["cta_url"] == "https://oraone.in/auth/sign-in"


# ── transport carries both parts ───────────────────────────────────────────


def test_send_email_hands_resend_html_and_text(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "resend_api_key", "test-key")
    monkeypatch.setattr(
        email_service.resend_client,
        "send",
        lambda **kwargs: sent.append(kwargs) or True,
    )
    ok = email_service.send_email(
        to="owner@example.com",
        subject="New lead captured in OraOne",
        template="lead_alert.html",
        context=dict(SAMPLES["lead_alert.html"]),
    )
    assert ok is True
    assert "View leads" in sent[0]["html"]
    assert "https://oraone.in/studio/leads" in sent[0]["text"]
    assert "Ravi Kumar" in sent[0]["text"]


def test_smtp_message_is_multipart_text_then_html(monkeypatch):
    captured = {}

    class FakeServer:
        def __init__(self, *args, **kwargs):
            pass

        def starttls(self, **kwargs):
            pass

        def login(self, *args):
            pass

        def sendmail(self, sender, recipients, message):
            captured["message"] = message

        def quit(self):
            pass

    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeServer)
    html_body, text_body = _render("lead_alert.html")
    assert email_service._send_via_smtp(
        to="owner@example.com",
        subject="New lead captured in OraOne",
        html_body=html_body,
        text_body=text_body,
        cfg={
            "host": "127.0.0.1",
            "port": 1025,
            "user": None,
            "password": None,
            "from": "auth@oraone.in",
            "use_ssl": False,
            "use_starttls": False,
        },
    )
    parsed = email.message_from_string(captured["message"])
    parts = [
        part.get_content_type() for part in parsed.walk() if not part.is_multipart()
    ]
    assert parts == ["text/plain", "text/html"]
