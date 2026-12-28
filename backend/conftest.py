"""Load .env for pytest before any `app.*` modules are imported.

`app.core.config` raises at import time if `JWT_SECRET_KEY` isn't set (or is
too short). We want pytest to find it in `backend/.env` just like uvicorn
does at server start.
"""

from pathlib import Path

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

# ── AI budget defaults ──────────────────────────────────────────────────────
# Most tests run without a database. By default a reservation succeeds and
# settlement does nothing. Budget tests use the real functions kept below.
from app.services import usage_service as _usage_service  # noqa: E402
from app.services.usage_service import (  # noqa: E402
    ai_reservations as _usage_ai_reservations,
)
from app.services.usage_service import (  # noqa: E402
    counters as _usage_counters,
)
from app.services.usage_service import (  # noqa: E402
    reservations as _usage_reservations,
)

REAL_RESERVE_METERED = _usage_service.reserve_metered
REAL_SETTLE_METERED = _usage_service.settle_metered
REAL_RESERVE_COUNTER = _usage_service.reserve_counter


@pytest.fixture(autouse=True)
def _ai_budget_allows_by_default(monkeypatch):
    async def _reserve(*_args, **_kwargs):
        return True

    async def _settle(*_args, **_kwargs):
        return None

    # Patch the package (external callers) and the submodules whose
    # functions look these names up in their own globals.
    for module in (_usage_service, _usage_reservations, _usage_ai_reservations):
        monkeypatch.setattr(module, "reserve_metered", _reserve)
        monkeypatch.setattr(module, "settle_metered", _settle)
    # The widget daily-message cap uses the same conditional-upsert pattern;
    # without this stub those tests need a real Postgres session.
    monkeypatch.setattr(_usage_service, "reserve_counter", _reserve)
    monkeypatch.setattr(_usage_counters, "reserve_counter", _reserve)


@pytest.fixture(autouse=True)
def _calling_guardrails_enabled(monkeypatch):
    """Voice/calling tests exercise the enabled path explicitly.

    Production calling is off unless the guardrail settings are deliberately
    configured (see app.services.calls.guardrails). Tests that verify the
    fail-closed defaults override or delete these values themselves.
    """
    monkeypatch.setenv("VOICE_CALLING_ENABLED", "true")
    monkeypatch.delenv("VOICE_CALLING_KILL_SWITCH", raising=False)
    monkeypatch.setenv("VOICE_CALLING_ORG_MINUTE_CAP", "100000")
    monkeypatch.setenv("VOICE_CALLING_ORG_SPEND_CAP_INR", "1000000")
    monkeypatch.setenv("VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR", "15")
    monkeypatch.delenv("VOICE_CALLING_MAX_CALL_SECONDS", raising=False)
    monkeypatch.delenv("VOICE_CALLING_CAP_WINDOW_DAYS", raising=False)


@pytest.fixture(autouse=True)
def _no_live_mail_provider(monkeypatch):
    """Tests never reach the mail provider.

    A developer machine may have a real Resend key in its environment. Clearing it
    here means no test can send email; tests that exercise Resend pass an explicit
    stub or a mock transport.
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "resend_api_key", "")


@pytest.fixture(autouse=True)
def _no_ambient_proxy(monkeypatch):
    """Tests never route through (or parse) the developer machine's proxy env.

    httpx reads HTTP(S)_PROXY / NO_PROXY at client construction. A NO_PROXY
    value containing a bare ``::1`` entry makes httpx raise InvalidURL before
    any request is sent, which silently turned provider-send tests into
    failures on proxied machines while CI stayed green. Clearing the vars
    keeps the suite hermetic and identical everywhere.
    """
    for name in (
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "no_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)
