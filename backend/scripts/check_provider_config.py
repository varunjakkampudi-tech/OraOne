#!/usr/bin/env python3
"""Dry-run provider configuration check: presence and format only.

Reads provider settings from the process environment and/or ``--env-file``
arguments and reports, per provider, whether it is configured, partially
configured (half-set, which is how providers break silently), or off.

This script makes **no network calls**, sends nothing, spends nothing, and
never prints a setting value -- only setting names and verdicts -- so its
output is safe to paste into a ticket or chat.

Usage:
    python backend/scripts/check_provider_config.py
    python backend/scripts/check_provider_config.py \
        --env-file .env.production --env-file backend/.env.production
    python backend/scripts/check_provider_config.py --require resend,openrouter

Exit code is 0 when every provider is either fully configured or cleanly
off (and every ``--require``d provider is configured), 1 otherwise.
OpenRouter and a mail provider (Resend or complete SMTP) are always
required, matching ``app.core.startup_checks``.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

# Same placeholder markers as app.core.startup_checks: a public repo's
# example values must never count as configured.
_PLACEHOLDER_MARKERS = (
    "change-me",
    "changeme",
    "placeholder",
    "example",
    "test-only",
    "not-a-secret",
    "dummy",
    "replace-me",
    "your-",
    "xxxx",
    "todo",
)

_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")
_EMAIL_RE = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")
# Mirrors _VOICE_ID in app.services.voice.tts.
_ELEVENLABS_VOICE_ID_RE = re.compile(r"^[A-Za-z0-9]{8,64}$")
_TWILIO_SID_RE = re.compile(r"^AC[0-9a-fA-F]{32}$")
_TWILIO_API_KEY_SID_RE = re.compile(r"^SK[0-9a-fA-F]{32}$")

PROVIDERS = (
    "openrouter",
    "resend",
    "smtp",
    "whatsapp",
    "instagram",
    "twilio",
    "elevenlabs",
    "turnstile",
)


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines. Values are kept in memory only, never printed."""
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


class Report:
    """Collects per-provider verdicts without ever holding printed values."""

    def __init__(self, env: dict[str, str]) -> None:
        self.env = env
        self.lines: list[str] = []
        self.problems: list[str] = []
        self.configured: set[str] = set()

    def value(self, name: str) -> str:
        return (self.env.get(name) or "").strip()

    def present(self, name: str) -> bool:
        return bool(self.value(name))

    def is_placeholder(self, name: str) -> bool:
        lowered = self.value(name).lower()
        return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)

    def ok(self, provider: str, detail: str) -> None:
        self.configured.add(provider)
        self.lines.append(f"[ok]      {provider}: configured ({detail})")

    def off(self, provider: str, detail: str = "no settings set") -> None:
        self.lines.append(f"[off]     {provider}: off ({detail})")

    def problem(self, provider: str, detail: str) -> None:
        self.problems.append(f"{provider}: {detail}")
        self.lines.append(f"[PROBLEM] {provider}: {detail}")

    def warn(self, provider: str, detail: str) -> None:
        self.lines.append(f"[warn]    {provider}: {detail}")

    def check_placeholders(self, provider: str, names: tuple[str, ...]) -> bool:
        """Flag placeholder values. Returns False when any were found."""
        bad = [
            name for name in names if self.present(name) and self.is_placeholder(name)
        ]
        for name in bad:
            self.problem(provider, f"{name} holds a placeholder value")
        return not bad


def _check_public_base_url(report: Report, provider: str) -> bool:
    """PUBLIC_API_BASE_URL must be an https origin; Twilio signs URLs built from it."""
    raw = report.value("PUBLIC_API_BASE_URL")
    if not raw:
        report.problem(provider, "PUBLIC_API_BASE_URL is not set (required here)")
        return False
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.netloc:
        report.problem(provider, "PUBLIC_API_BASE_URL must be an https:// origin")
        return False
    if parsed.path not in ("", "/") or parsed.query:
        report.warn(
            provider,
            "PUBLIC_API_BASE_URL has a path/query; webhook signatures are "
            "built from it verbatim, so an origin only is expected",
        )
    return True


def check_openrouter(report: Report) -> None:
    if not report.present("OPENROUTER_API_KEY"):
        report.problem(
            "openrouter", "OPENROUTER_API_KEY is not set (required for AI replies)"
        )
        return
    if not report.check_placeholders("openrouter", ("OPENROUTER_API_KEY",)):
        return
    if not report.value("OPENROUTER_API_KEY").startswith("sk-or-"):
        report.warn(
            "openrouter",
            "OPENROUTER_API_KEY does not start with sk-or- (check it is an OpenRouter key)",
        )
    base = report.value("OPENROUTER_BASE_URL")
    if base and not base.startswith("https://"):
        report.problem("openrouter", "OPENROUTER_BASE_URL must be an https:// URL")
        return
    model = report.value("OPENROUTER_MODEL")
    if model and "/" not in model:
        report.warn(
            "openrouter",
            "OPENROUTER_MODEL has no provider/ prefix (expected e.g. google/gemini-2.5-flash)",
        )
    for cap in ("AI_DAILY_USD_CAP", "AI_MONTHLY_USD_CAP"):
        raw = report.value(cap)
        if raw:
            try:
                if float(raw) <= 0:
                    raise ValueError
            except ValueError:
                report.problem("openrouter", f"{cap} must be a positive number")
                return
    report.ok("openrouter", "key present; spend caps checked")


def check_resend(report: Report) -> None:
    if not report.present("RESEND_API_KEY"):
        report.off("resend", "RESEND_API_KEY not set; SMTP fallback applies")
        return
    if not report.check_placeholders("resend", ("RESEND_API_KEY",)):
        return
    if not report.value("RESEND_API_KEY").startswith("re_"):
        report.warn(
            "resend",
            "RESEND_API_KEY does not start with re_ (check it is a Resend key)",
        )
    sender = report.value("RESEND_FROM") or "OraOne <auth@oraone.in>"
    match = _EMAIL_RE.search(sender)
    if not match:
        report.problem("resend", "RESEND_FROM does not contain an email address")
        return
    domain = match.group(0).rsplit("@", 1)[1]
    report.ok(
        "resend", f"key present; sender domain {domain} must be verified in Resend"
    )


def check_smtp(report: Report) -> None:
    names = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
    present = [name for name in names if report.present(name)]
    if not present:
        report.off("smtp")
        return
    if len(present) != len(names):
        missing = ", ".join(name for name in names if name not in present)
        report.problem("smtp", f"partially configured; missing {missing}")
        return
    if not report.check_placeholders("smtp", names):
        return
    port = report.value("SMTP_PORT")
    if port:
        try:
            port_number = int(port)
            if not 1 <= port_number <= 65535:
                raise ValueError
        except ValueError:
            report.problem("smtp", "SMTP_PORT must be a valid TCP port")
            return
        use_ssl = report.value("SMTP_USE_SSL").lower() in ("1", "true", "yes")
        if port_number == 465 and not use_ssl:
            report.warn(
                "smtp", "SMTP_PORT 465 usually needs SMTP_USE_SSL=true (implicit TLS)"
            )
        if port_number == 587 and use_ssl:
            report.warn(
                "smtp", "SMTP_PORT 587 usually needs SMTP_USE_SSL=false (STARTTLS)"
            )
    report.ok("smtp", "host/user/password present")


def check_whatsapp(report: Report) -> None:
    names = (
        "META_WHATSAPP_ACCESS_TOKEN",
        "META_WHATSAPP_APP_SECRET",
        "META_WHATSAPP_VERIFY_TOKEN",
    )
    present = [name for name in names if report.present(name)]
    if not present:
        report.off("whatsapp")
        return
    if len(present) != len(names):
        missing = ", ".join(name for name in names if name not in present)
        report.problem(
            "whatsapp",
            f"partially configured; missing {missing} (token sends, app secret "
            "verifies signatures, verify token answers Meta's handshake)",
        )
        return
    if not report.check_placeholders("whatsapp", names):
        return
    if len(report.value("META_WHATSAPP_VERIFY_TOKEN")) < 16:
        report.warn(
            "whatsapp", "META_WHATSAPP_VERIFY_TOKEN is short; use a long random value"
        )
    report.ok(
        "whatsapp",
        "token, app secret and verify token present (per-agent phone_number_id is set in the dashboard)",
    )


def check_instagram(report: Report) -> None:
    if not report.present("META_INSTAGRAM_ACCESS_TOKEN"):
        report.off("instagram")
        return
    # Code reuses the WhatsApp-named app secret / verify token for Instagram.
    shared = ("META_WHATSAPP_APP_SECRET", "META_WHATSAPP_VERIFY_TOKEN")
    missing = [name for name in shared if not report.present(name)]
    if missing:
        report.problem(
            "instagram",
            "token set but shared Meta settings missing: " + ", ".join(missing),
        )
        return
    if not report.check_placeholders("instagram", ("META_INSTAGRAM_ACCESS_TOKEN",)):
        return
    report.ok(
        "instagram",
        "token present; shared app secret/verify token present (per-agent instagram_account_id is set in the dashboard)",
    )


def check_twilio(report: Report) -> None:
    names = (
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_API_KEY_SID",
        "TWILIO_API_KEY_SECRET",
        "TWILIO_PHONE_NUMBER",
    )
    present = [name for name in names if report.present(name)]
    if not present:
        report.off("twilio")
        return
    # The auth token stays required even with an API key pair: webhook
    # signatures are HMACs computed with it, and an API key secret cannot
    # verify them. The API key pair itself is all-or-nothing.
    missing = [
        name
        for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN")
        if not report.present(name)
    ]
    api_key_sid = report.present("TWILIO_API_KEY_SID")
    api_key_secret = report.present("TWILIO_API_KEY_SECRET")
    if api_key_sid != api_key_secret:
        missing.append("TWILIO_API_KEY_SECRET" if api_key_sid else "TWILIO_API_KEY_SID")
    if missing:
        report.problem("twilio", "partially configured; missing " + ", ".join(missing))
        return
    if not report.check_placeholders("twilio", names):
        return
    if not _TWILIO_SID_RE.match(report.value("TWILIO_ACCOUNT_SID")):
        report.warn("twilio", "TWILIO_ACCOUNT_SID does not look like AC + 32 hex chars")
    if api_key_sid and not _TWILIO_API_KEY_SID_RE.match(
        report.value("TWILIO_API_KEY_SID")
    ):
        report.warn("twilio", "TWILIO_API_KEY_SID does not look like SK + 32 hex chars")
    number = report.value("TWILIO_PHONE_NUMBER")
    if not number:
        report.warn(
            "twilio",
            "TWILIO_PHONE_NUMBER not set; outbound calls/SMS verification codes cannot be sent",
        )
    elif not _E164_RE.match(number):
        report.problem("twilio", "TWILIO_PHONE_NUMBER must be E.164, e.g. +14155550123")
        return
    handoff = report.value("VOICE_HANDOFF_NUMBER")
    if handoff and not _E164_RE.match(handoff):
        report.warn(
            "twilio", "VOICE_HANDOFF_NUMBER is not E.164; voice handoff will be skipped"
        )
    if not _check_public_base_url(report, "twilio"):
        return
    report.ok(
        "twilio",
        "SID/token present; public base URL is https; REST auth via "
        + ("API key pair" if api_key_sid else "auth token"),
    )


def check_elevenlabs(report: Report) -> None:
    key = report.present("ELEVENLABS_API_KEY")
    voice = report.present("ELEVENLABS_VOICE_ID")
    if not key and not voice:
        report.off("elevenlabs", "Twilio built-in voice will be used")
        return
    if key != voice:
        missing = "ELEVENLABS_VOICE_ID" if key else "ELEVENLABS_API_KEY"
        report.problem(
            "elevenlabs",
            f"partially configured; missing {missing} (both are required, "
            "otherwise the Twilio voice silently applies)",
        )
        return
    if not report.check_placeholders("elevenlabs", ("ELEVENLABS_API_KEY",)):
        return
    if not _ELEVENLABS_VOICE_ID_RE.match(report.value("ELEVENLABS_VOICE_ID")):
        report.problem(
            "elevenlabs",
            "ELEVENLABS_VOICE_ID is malformed (8-64 letters/digits); Twilio voice would apply",
        )
        return
    if not _check_public_base_url(report, "elevenlabs"):
        return
    if not report.present("REDIS_URL"):
        report.warn(
            "elevenlabs",
            "REDIS_URL not set; synthesized audio cache is per-process (multi-worker voice can 404)",
        )
    report.ok("elevenlabs", "key and voice id present")


def check_turnstile(report: Report) -> None:
    site = report.present("TURNSTILE_SITE_KEY")
    secret = report.present("TURNSTILE_SECRET_KEY")
    if not site and not secret:
        report.off("turnstile", "CAPTCHA off; rate limits and email codes still apply")
        return
    if site != secret:
        # Site-only renders nothing verifiable; secret-only makes the backend
        # demand a token the browser never sends, refusing every request.
        missing = "TURNSTILE_SECRET_KEY" if site else "TURNSTILE_SITE_KEY"
        report.problem(
            "turnstile",
            f"partially configured; missing {missing} (both keys or neither)",
        )
        return
    if not report.check_placeholders(
        "turnstile", ("TURNSTILE_SITE_KEY", "TURNSTILE_SECRET_KEY")
    ):
        return
    report.ok("turnstile", "both keys present; CAPTCHA will be required (fail closed)")


_CHECKS = {
    "openrouter": check_openrouter,
    "resend": check_resend,
    "smtp": check_smtp,
    "whatsapp": check_whatsapp,
    "instagram": check_instagram,
    "twilio": check_twilio,
    "elevenlabs": check_elevenlabs,
    "turnstile": check_turnstile,
}


def evaluate(env: dict[str, str], required: set[str]) -> Report:
    report = Report(env)
    for provider in PROVIDERS:
        _CHECKS[provider](report)
    if "resend" not in report.configured and "smtp" not in report.configured:
        if not any(p.startswith(("resend:", "smtp:")) for p in report.problems):
            report.problem(
                "mail",
                "no mail provider configured; set RESEND_API_KEY or complete "
                "SMTP_HOST/SMTP_USER/SMTP_PASSWORD (sign-in is passwordless)",
            )
    for provider in sorted(required):
        if provider not in report.configured and not any(
            p.startswith(f"{provider}:") for p in report.problems
        ):
            report.problem(provider, "required (--require) but not configured")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--env-file",
        action="append",
        default=[],
        metavar="PATH",
        help="env file to read (repeatable; later files override earlier). "
        "Without it, the process environment is checked.",
    )
    parser.add_argument(
        "--require",
        default="",
        metavar="LIST",
        help="comma-separated providers that must be configured: "
        + ", ".join(PROVIDERS),
    )
    args = parser.parse_args(argv)

    required = {
        item.strip().lower() for item in args.require.split(",") if item.strip()
    }
    unknown = required - set(PROVIDERS)
    if unknown:
        parser.error("unknown provider(s): " + ", ".join(sorted(unknown)))

    env: dict[str, str] = {}
    seen: dict[str, str] = {}
    mismatched: list[str] = []
    if args.env_file:
        for raw_path in args.env_file:
            path = Path(raw_path)
            if not path.is_file():
                print(f"env file not found: {raw_path}", file=sys.stderr)
                return 2
            values = parse_env_file(path)
            for key, value in values.items():
                if key in seen and seen[key] != value and value and seen[key]:
                    mismatched.append(key)
                if value:
                    seen[key] = value
            env.update({k: v for k, v in values.items() if v})
    else:
        env = dict(os.environ)

    report = evaluate(env, required)
    for key in sorted(set(mismatched)):
        # Root and backend production env files must agree on shared keys
        # (OPENROUTER_API_KEY, DB_PASSWORD, REDIS_PASSWORD).
        report.problem("env-files", f"{key} differs between the given env files")

    print("Provider configuration dry-run (no network, no values shown):")
    for line in report.lines:
        print(f"  {line}")
    if report.problems:
        print(f"\n{len(report.problems)} problem(s) to fix before live testing.")
        return 1
    print(
        "\nNo configuration problems found. Live tests are still required; "
        "this check cannot prove a credential works."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
