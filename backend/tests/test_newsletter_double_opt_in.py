"""Newsletter double opt-in + Turnstile handling on the subscribe route.

No database or network: rows live in a fake session that resolves the
service's ``select`` statements by their bound parameters (so token
lookups really are by stored hash, never by raw token), the mail sender
is a capture fake, and Turnstile siteverify is a mock transport.

Pinned behaviour:

- Subscribe only records ``pending`` and emails a confirmation link; the
  address is not subscribed until the link is opened.
- The confirmation token is stored hashed, expires, and is single-use;
  a fresh subscribe rotates it. Unsubscribe works from the emailed token,
  is idempotent within a cycle, and kills any pending confirmation link.
- A repeat subscribe inside the per-address resend cooldown sends no new
  email and does not rotate the delivered link, with the identical 202
  response; after the cooldown (or after a provider refusal, which
  clears the claim) a repeat subscribe resends with fresh links.
- No mail provider / no public link base / provider refusal is an honest
  503, never a claim that a confirmation email is on its way.
- Turnstile: keys off means explicitly off (no captcha claim in the
  response); a configured secret fails closed on a missing, invalid, or
  unverifiable token, storing and emailing nothing.
"""

from __future__ import annotations

import hashlib
import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.api.contact.routes import register_contact_routes
from app.database.models.contact import NewsletterSubscriber
from app.services import newsletter, turnstile

EMAIL = "reader@example.com"
BACKEND = Path(__file__).resolve().parents[1]


class _FakeSession:
    """In-memory session resolving selects by their bound parameters."""

    def __init__(self):
        self.rows: list[NewsletterSubscriber] = []
        self.info: dict = {}
        self.commits = 0
        # Non-PostgreSQL dialect: the RLS stamp records context without
        # issuing set_config, exactly as on a SQLite unit-test session.
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    def add(self, row):
        if row.id is None:
            row.id = uuid.uuid4()
        self.rows.append(row)

    async def scalar(self, stmt):
        values = list(stmt.compile().params.values())
        for row in self.rows:
            if any(
                value in (row.email, row.confirm_token_hash, row.unsubscribe_token_hash)
                for value in values
            ):
                return row
        return None

    async def execute(self, _stmt):  # pragma: no cover - stamp is skipped
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.setattr(turnstile, "_TRANSPORT", None)
    for name in ("BACKEND_PUBLIC_URL", "PUBLIC_BACKEND_URL", "APP_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FRONTEND_URL", "https://example.test")

    sent: list[dict] = []
    mail = SimpleNamespace(configured=True, accepts=True)

    def fake_send_email(**kwargs):
        sent.append(kwargs)
        return mail.accepts

    monkeypatch.setattr(
        newsletter.email_service, "delivery_configured", lambda: mail.configured
    )
    monkeypatch.setattr(newsletter.email_service, "send_email", fake_send_email)

    session = _FakeSession()

    async def fake_get_db():
        yield session

    api = APIRouter(prefix="/api")
    register_contact_routes(api, fake_get_db)
    app = FastAPI()
    app.include_router(api)
    return SimpleNamespace(
        client=TestClient(app), session=session, sent=sent, mail=mail
    )


def _tokens(sent_email: dict) -> tuple[str, str]:
    confirm = parse_qs(urlparse(sent_email["context"]["confirm_url"]).query)["token"][0]
    unsubscribe = parse_qs(urlparse(sent_email["context"]["unsubscribe_url"]).query)[
        "token"
    ][0]
    return confirm, unsubscribe


def _subscribe(harness, email=EMAIL, **extra):
    return harness.client.post("/api/newsletter", json={"email": email, **extra})


# ── double opt-in ─────────────────────────────────────────────────────────


def test_subscribe_records_pending_and_emails_confirmation(harness):
    before = datetime.now(timezone.utc)
    resp = _subscribe(harness, email="Reader@Example.com")
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "pending_confirmation"
    assert "Subscribed successfully" not in body["message"]

    (row,) = harness.session.rows
    assert row.email == EMAIL  # normalised to lowercase
    assert row.status == "pending"  # not subscribed yet
    assert row.confirmed_at is None

    (sent_email,) = harness.sent
    assert sent_email["to"] == EMAIL
    assert sent_email["template"] == "newsletter_confirm.html"
    confirm_token, unsubscribe_token = _tokens(sent_email)
    assert sent_email["context"]["confirm_url"].startswith(
        "https://example.test/api/newsletter/confirm?token="
    )
    # Only hashes are stored; the raw tokens exist only in the email.
    assert row.confirm_token_hash == hashlib.sha256(confirm_token.encode()).hexdigest()
    assert (
        row.unsubscribe_token_hash
        == hashlib.sha256(unsubscribe_token.encode()).hexdigest()
    )
    assert confirm_token not in (row.confirm_token_hash, row.unsubscribe_token_hash)
    # Expiry is ~48 hours out.
    assert before + timedelta(hours=47) < row.confirm_token_expires_at
    assert row.confirm_token_expires_at < before + timedelta(hours=49)


def test_confirm_link_confirms_once_then_token_is_dead(harness):
    _subscribe(harness)
    confirm_token, _ = _tokens(harness.sent[0])
    (row,) = harness.session.rows
    assert row.status == "pending"

    resp = harness.client.get(
        "/api/newsletter/confirm", params={"token": confirm_token}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "confirmed"
    assert resp.headers["cache-control"] == "no-store"
    assert row.status == "confirmed"
    assert row.confirmed_at is not None
    assert row.confirm_token_hash is None
    assert row.confirm_token_expires_at is None

    # Single-use: replaying the same link is refused, state unchanged.
    resp = harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    assert resp.status_code == 400, resp.text
    assert row.status == "confirmed"


def test_confirm_wrong_and_expired_tokens_stay_pending(harness):
    _subscribe(harness)
    confirm_token, _ = _tokens(harness.sent[0])
    (row,) = harness.session.rows

    resp = harness.client.post(
        "/api/newsletter/confirm", json={"token": "not-the-token"}
    )
    assert resp.status_code == 400, resp.text
    assert row.status == "pending"
    assert row.confirm_token_hash is not None  # real link still usable

    row.confirm_token_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    resp = harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    assert resp.status_code == 400, resp.text
    assert row.status == "pending"  # expired link never subscribes anyone
    assert row.confirmed_at is None
    assert row.confirm_token_hash is None  # dead link retired


def test_unsubscribe_after_confirm_and_idempotent(harness):
    _subscribe(harness)
    confirm_token, unsubscribe_token = _tokens(harness.sent[0])
    harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    (row,) = harness.session.rows
    assert row.status == "confirmed"

    resp = harness.client.post(
        "/api/newsletter/unsubscribe", json={"token": unsubscribe_token}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "unsubscribed"
    assert row.status == "unsubscribed"
    assert row.unsubscribed_at is not None

    # Same link again: still unsubscribed, no error.
    resp = harness.client.get(
        "/api/newsletter/unsubscribe", params={"token": unsubscribe_token}
    )
    assert resp.status_code == 200, resp.text
    assert row.status == "unsubscribed"

    resp = harness.client.post(
        "/api/newsletter/unsubscribe", json={"token": "not-the-token"}
    )
    assert resp.status_code == 400, resp.text


def test_unsubscribe_while_pending_kills_confirmation_link(harness):
    _subscribe(harness)
    confirm_token, unsubscribe_token = _tokens(harness.sent[0])
    resp = harness.client.post(
        "/api/newsletter/unsubscribe", json={"token": unsubscribe_token}
    )
    assert resp.status_code == 200, resp.text

    resp = harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    assert resp.status_code == 400, resp.text
    (row,) = harness.session.rows
    assert row.status == "unsubscribed"
    assert row.confirmed_at is None


def test_resubscribe_rotates_tokens_and_requires_fresh_confirmation(harness):
    _subscribe(harness)
    old_confirm, old_unsubscribe = _tokens(harness.sent[0])
    harness.client.post("/api/newsletter/confirm", json={"token": old_confirm})
    harness.client.post("/api/newsletter/unsubscribe", json={"token": old_unsubscribe})

    resp = _subscribe(harness)
    assert resp.status_code == 202, resp.text
    (row,) = harness.session.rows
    assert row.status == "pending"  # must confirm again, not auto-restored
    assert row.confirmed_at is None
    assert len(harness.sent) == 2
    new_confirm, new_unsubscribe = _tokens(harness.sent[1])
    assert new_confirm != old_confirm
    assert new_unsubscribe != old_unsubscribe

    # Links from the previous cycle are dead.
    assert (
        harness.client.post(
            "/api/newsletter/unsubscribe", json={"token": old_unsubscribe}
        ).status_code
        == 400
    )
    resp = harness.client.post("/api/newsletter/confirm", json={"token": new_confirm})
    assert resp.status_code == 200, resp.text
    assert row.status == "confirmed"


def test_resubscribe_while_pending_after_cooldown_rotates_link(harness):
    _subscribe(harness)
    old_confirm, _ = _tokens(harness.sent[0])
    (row,) = harness.session.rows
    # Age the cooldown claim past the window: the next subscribe is a
    # genuine resend and rotates the link as before.
    row.confirmation_email_sent_at = (
        datetime.now(timezone.utc)
        - newsletter.CONFIRMATION_RESEND_COOLDOWN
        - timedelta(seconds=1)
    )
    _subscribe(harness)
    assert len(harness.sent) == 2
    new_confirm, _ = _tokens(harness.sent[1])
    assert new_confirm != old_confirm

    assert (
        harness.client.post(
            "/api/newsletter/confirm", json={"token": old_confirm}
        ).status_code
        == 400
    )
    assert (
        harness.client.post(
            "/api/newsletter/confirm", json={"token": new_confirm}
        ).status_code
        == 200
    )


def test_resubscribe_while_confirmed_is_generic_and_sends_nothing(harness):
    first = _subscribe(harness)
    confirm_token, _ = _tokens(harness.sent[0])
    harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})

    again = _subscribe(harness)
    assert again.status_code == 202, again.text
    # Identical response: subscription status is not leaked to whoever
    # typed the address, and no new confirmation email is sent.
    assert again.json() == first.json()
    assert len(harness.sent) == 1
    (row,) = harness.session.rows
    assert row.status == "confirmed"


# ── honest failure when confirmation email cannot be sent ─────────────────


def test_no_mail_provider_is_503_and_stores_nothing(harness):
    harness.mail.configured = False
    resp = _subscribe(harness)
    assert resp.status_code == 503, resp.text
    assert harness.session.rows == []
    assert harness.sent == []


def test_no_public_base_url_is_503_and_stores_nothing(harness, monkeypatch):
    monkeypatch.delenv("FRONTEND_URL")
    resp = _subscribe(harness)
    assert resp.status_code == 503, resp.text
    assert harness.session.rows == []
    assert harness.sent == []


def test_provider_refusal_is_503_and_row_stays_pending(harness):
    harness.mail.accepts = False
    resp = _subscribe(harness)
    assert resp.status_code == 503, resp.text
    (row,) = harness.session.rows
    assert row.status == "pending"  # never presented as subscribed
    assert row.confirmed_at is None


# ── Turnstile on the newsletter route ─────────────────────────────────────


def _enable_turnstile(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key-test")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key-test")


def test_turnstile_off_is_explicit_and_makes_no_verified_claim(harness):
    assert turnstile.captcha_config() == {"enabled": False, "site_key": None}
    resp = _subscribe(harness)
    assert resp.status_code == 202, resp.text
    assert "captcha" not in resp.text.lower()
    assert "verified" not in resp.text.lower()
    (row,) = harness.session.rows
    assert row.status == "pending"


def test_turnstile_site_key_only_stays_off_until_secret_configured(
    harness, monkeypatch
):
    # Documented fail mode (app/services/turnstile.py): the widget is
    # enabled only when both keys are set; a lone site key renders
    # nothing and verifies nothing, and the response claims neither.
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key-test")
    assert turnstile.captcha_config() == {"enabled": False, "site_key": None}
    resp = _subscribe(harness)
    assert resp.status_code == 202, resp.text
    assert "verified" not in resp.text.lower()


def test_turnstile_secret_only_fails_closed(harness, monkeypatch):
    # A configured secret is never silently ignored, even without a site
    # key for the widget.
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key-test")
    resp = _subscribe(harness)
    assert resp.status_code == 400, resp.text
    assert harness.session.rows == []
    assert harness.sent == []


def test_turnstile_enabled_missing_invalid_and_unreachable_fail_closed(
    harness, monkeypatch
):
    _enable_turnstile(monkeypatch)

    resp = _subscribe(harness)
    assert resp.status_code == 400, resp.text  # missing token

    monkeypatch.setattr(
        turnstile,
        "_TRANSPORT",
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"success": False})
        ),
    )
    resp = _subscribe(harness, turnstile_token="bad")
    assert resp.status_code == 403, resp.text  # rejected token

    def unreachable(request):
        raise httpx.ConnectError("unreachable", request=request)

    monkeypatch.setattr(turnstile, "_TRANSPORT", httpx.MockTransport(unreachable))
    resp = _subscribe(harness, turnstile_token="token-abc")
    assert resp.status_code == 403, resp.text  # verification unavailable

    # Nothing was stored or emailed for any refused attempt.
    assert harness.session.rows == []
    assert harness.sent == []


def test_turnstile_enabled_valid_token_reaches_pending(harness, monkeypatch):
    _enable_turnstile(monkeypatch)
    monkeypatch.setattr(
        turnstile,
        "_TRANSPORT",
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"success": True})
        ),
    )
    resp = _subscribe(harness, turnstile_token="good")
    assert resp.status_code == 202, resp.text
    (row,) = harness.session.rows
    assert row.status == "pending"  # captcha pass is not a subscription
    assert len(harness.sent) == 1


# ── model, migration, template pins ───────────────────────────────────────


def test_model_and_migration_carry_double_opt_in_state():
    columns = NewsletterSubscriber.__table__.columns
    for name in (
        "status",
        "confirmed_at",
        "unsubscribed_at",
        "confirm_token_hash",
        "confirm_token_expires_at",
        "unsubscribe_token_hash",
        "confirmation_email_sent_at",
    ):
        assert name in columns, name
    assert columns["status"].server_default.arg == "pending"
    constraint_names = {
        constraint.name for constraint in NewsletterSubscriber.__table__.constraints
    }
    assert "ck_newsletter_subscribers_status" in constraint_names

    path = BACKEND / "alembic/versions/20261223_0082_newsletter_double_opt_in.py"
    spec = importlib.util.spec_from_file_location("newsletter_0082", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "0082_newsletter_double_opt_in"
    assert migration.down_revision == "0081_rls_force"

    path = (
        BACKEND / "alembic/versions/20261223_0086_newsletter_confirmation_cooldown.py"
    )
    spec = importlib.util.spec_from_file_location("newsletter_0085", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "0086_newsletter_confirmation_cooldown"
    assert migration.down_revision == "0085_booking_requests"
    # Pending rows with a live link are backfilled from the link expiry
    # minus its 48-hour lifetime, so deploy opens no fresh resend window.
    source = path.read_text()
    assert "confirm_token_expires_at - interval '48 hours'" in source


def test_confirmation_template_renders_both_links():
    from app.services import email_service

    html = email_service.render(
        "newsletter_confirm.html",
        "Confirm your OraOne newsletter subscription",
        {
            "confirm_url": "https://example.test/api/newsletter/confirm?token=a",
            "unsubscribe_url": "https://example.test/api/newsletter/unsubscribe?token=b",
            "expires_in": "48 hours",
        },
    )
    assert "https://example.test/api/newsletter/confirm?token=a" in html
    assert "https://example.test/api/newsletter/unsubscribe?token=b" in html
    assert "48 hours" in html


# ── abuse guard: per-address resend cooldown ──────────────────────────────


def test_repeat_subscribe_within_cooldown_sends_only_one_email(harness):
    first = _subscribe(harness)
    (row,) = harness.session.rows
    assert row.confirmation_email_sent_at is not None
    confirm_hash = row.confirm_token_hash
    unsubscribe_hash = row.unsubscribe_token_hash
    confirm_token, _ = _tokens(harness.sent[0])

    second = _subscribe(harness)
    third = _subscribe(harness)
    # Same generic response either way (no subscription-status leak) ...
    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    assert third.status_code == 202, third.text
    assert second.json() == first.json()
    assert third.json() == first.json()
    # ... but repeats inside the cooldown must not email again, and must
    # not rotate away the confirmation link already delivered.
    assert len(harness.sent) == 1
    assert row.confirm_token_hash == confirm_hash
    assert row.unsubscribe_token_hash == unsubscribe_hash
    assert row.status == "pending"

    # The originally delivered link still confirms.
    resp = harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    assert resp.status_code == 200, resp.text
    assert row.status == "confirmed"


def test_cooldown_is_per_address(harness):
    _subscribe(harness)
    resp = _subscribe(harness, email="other@example.com")
    assert resp.status_code == 202, resp.text
    assert len(harness.sent) == 2
    assert harness.sent[1]["to"] == "other@example.com"


def test_provider_refusal_clears_cooldown_so_retry_resends(harness):
    harness.mail.accepts = False
    resp = _subscribe(harness)
    assert resp.status_code == 503, resp.text
    (row,) = harness.session.rows
    # Nothing was delivered, so no cooldown claim may hold the retry back.
    assert row.confirmation_email_sent_at is None

    harness.mail.accepts = True
    resp = _subscribe(harness)
    assert resp.status_code == 202, resp.text
    assert len(harness.sent) == 2  # refused attempt + accepted retry
    assert row.confirmation_email_sent_at is not None
    confirm_token, _ = _tokens(harness.sent[1])
    resp = harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    assert resp.status_code == 200, resp.text
    assert row.status == "confirmed"


def test_expired_link_resends_even_inside_cooldown(harness):
    _subscribe(harness)
    (row,) = harness.session.rows
    # The delivered link is dead; holding the address back would leave
    # it with no usable link, so a repeat subscribe must resend.
    row.confirm_token_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    resp = _subscribe(harness)
    assert resp.status_code == 202, resp.text
    assert len(harness.sent) == 2
    confirm_token, _ = _tokens(harness.sent[1])
    resp = harness.client.post("/api/newsletter/confirm", json={"token": confirm_token})
    assert resp.status_code == 200, resp.text
    assert row.status == "confirmed"
