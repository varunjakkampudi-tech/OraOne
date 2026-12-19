"""SMTP fallback transport modes, including the plain Mailpit-style server.

The real-backend journey in CI points the SMTP fallback at Mailpit, which
speaks plain SMTP with no STARTTLS and no login. Before SMTP_USE_STARTTLS
existed, ``_send_via_smtp`` upgraded every non-SSL connection with STARTTLS,
so that setup could never deliver a sign-in code. These tests pin the three
modes: implicit TLS, STARTTLS (the default for a plain connection), and
plain (explicit opt-out only).
"""

from __future__ import annotations

import pytest

from app.services import email_service


class _FakeServer:
    """Records the calls _send_via_smtp makes, in order."""

    instances: list["_FakeServer"] = []

    def __init__(self, host, port, **kwargs):
        self.host = host
        self.port = port
        self.kwargs = kwargs
        self.calls: list[tuple] = []
        _FakeServer.instances.append(self)

    def starttls(self, **kwargs):
        self.calls.append(("starttls",))

    def login(self, user, password):
        self.calls.append(("login", user))

    def sendmail(self, sender, recipients, message):
        self.calls.append(("sendmail", sender, tuple(recipients)))

    def quit(self):
        self.calls.append(("quit",))


@pytest.fixture(autouse=True)
def _fake_smtp(monkeypatch):
    _FakeServer.instances = []
    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeServer)
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", _FakeServer)


def _cfg(**overrides):
    cfg = {
        "host": "127.0.0.1",
        "port": 1025,
        "user": None,
        "password": None,
        "from": "auth@example.test",
        "use_ssl": False,
        "use_starttls": True,
    }
    cfg.update(overrides)
    return cfg


def _send(cfg):
    assert email_service._send_via_smtp(
        to="journey@example.test",
        subject="123456 is your OraOne sign-in code",
        html_body="<p>123456</p>",
        cfg=cfg,
    )
    assert len(_FakeServer.instances) == 1
    return _FakeServer.instances[0]


def test_plain_capture_server_needs_no_starttls_or_login():
    """Mailpit in CI: SMTP_USE_SSL=false, SMTP_USE_STARTTLS=false, no auth."""
    server = _send(_cfg(use_starttls=False))
    assert server.calls == [
        ("sendmail", "auth@example.test", ("journey@example.test",)),
        ("quit",),
    ]


def test_plain_connection_upgrades_with_starttls_by_default():
    server = _send(_cfg(user="relay@example.test", password="app-password"))
    assert server.calls == [
        ("starttls",),
        ("login", "relay@example.test"),
        ("sendmail", "auth@example.test", ("journey@example.test",)),
        ("quit",),
    ]


def test_implicit_tls_never_starttls():
    server = _send(_cfg(port=465, use_ssl=True, use_starttls=True))
    assert ("starttls",) not in server.calls


def test_smtp_config_reads_starttls_opt_out(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_USE_SSL", "false")
    monkeypatch.setenv("SMTP_FROM", "auth@example.test")
    monkeypatch.delenv("SMTP_USE_STARTTLS", raising=False)
    cfg = email_service._smtp_config()
    assert cfg is not None
    assert cfg["use_ssl"] is False
    assert cfg["use_starttls"] is True  # secure default

    monkeypatch.setenv("SMTP_USE_STARTTLS", "false")
    cfg = email_service._smtp_config()
    assert cfg is not None
    assert cfg["use_starttls"] is False
