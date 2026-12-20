"""Auth/usage/document-processing split: ownership + re-export identity."""

from __future__ import annotations

import importlib

import pytest

import conftest
from app.core.config import settings
from app.database.repositories.user_repository import UserRepository
from app.services import auth_service, document_processing, usage_service
from app.services.cache import get_shared_cache

AUTH_OWNERSHIP = {
    "_cache": "app.services.auth_service.common",
    "_code_key": "app.services.auth_service.common",
    "_hmac_digest": "app.services.auth_service.common",
    "_hash_code": "app.services.auth_service.common",
    "_hash_email_change_code": "app.services.auth_service.common",
    "_window_bucket": "app.services.auth_service.common",
    "_attempt_key": "app.services.auth_service.common",
    "_send_key": "app.services.auth_service.common",
    "_cooldown_key": "app.services.auth_service.common",
    "_guard_cache": "app.services.auth_service.common",
    "_guard_store": "app.services.auth_service.common",
    "_to_tokens_response": "app.services.auth_service.common",
    "EmailDeliveryError": "app.services.auth_service.common",
    "request_email_code": "app.services.auth_service.email_code",
    "_require_signup_acceptance": "app.services.auth_service.email_code",
    "verify_email_code": "app.services.auth_service.email_code",
    "dev_password_login": "app.services.auth_service.email_code",
    "_dev_password_login_allowed": "app.services.auth_service.email_code",
    "_issue_tokens": "app.services.auth_service.sessions",
    "refresh_tokens": "app.services.auth_service.sessions",
    "_account_is_active": "app.services.auth_service.sessions",
    "logout": "app.services.auth_service.sessions",
    "logout_all": "app.services.auth_service.sessions",
    "list_sessions": "app.services.auth_service.sessions",
    "revoke_session": "app.services.auth_service.sessions",
    "_email_change_key": "app.services.auth_service.email_change",
    "_email_change_attempt_key": "app.services.auth_service.email_change",
    "_email_change_send_key": "app.services.auth_service.email_change",
    "_email_change_cooldown_key": "app.services.auth_service.email_change",
    "_require_active_user": "app.services.auth_service.email_change",
    "request_email_change": "app.services.auth_service.email_change",
    "verify_email_change": "app.services.auth_service.email_change",
}

USAGE_OWNERSHIP = {
    "_usd_cap_micro": "app.services.usage_service.common",
    "_env_default_limit": "app.services.usage_service.common",
    "_now": "app.services.usage_service.common",
    "period_key": "app.services.usage_service.common",
    "_limit_for": "app.services.usage_service.common",
    "_metered_limit": "app.services.usage_service.common",
    "_plan_for": "app.services.usage_service.metering",
    "record_usage": "app.services.usage_service.metering",
    "_metered_value": "app.services.usage_service.metering",
    "_resource_count": "app.services.usage_service.metering",
    "_entry": "app.services.usage_service.metering",
    "usage_snapshot": "app.services.usage_service.metering",
    "check_quota": "app.services.usage_service.metering",
    "enforce_quota": "app.services.usage_service.metering",
    "reserve_metered": "app.services.usage_service.reservations",
    "settle_metered": "app.services.usage_service.reservations",
    "reserve_ai_tokens": "app.services.usage_service.reservations",
    "settle_ai_tokens": "app.services.usage_service.reservations",
    "AIReservation": "app.services.usage_service.ai_reservations",
    "estimate_prompt_tokens": "app.services.usage_service.ai_reservations",
    "estimate_cost_micro": "app.services.usage_service.ai_reservations",
    "reserve_ai_call": "app.services.usage_service.ai_reservations",
    "settle_ai_call": "app.services.usage_service.ai_reservations",
    "refund_ai_call": "app.services.usage_service.ai_reservations",
    "settle_from_response": "app.services.usage_service.ai_reservations",
    "reserve_counter": "app.services.usage_service.counters",
    "record_counter": "app.services.usage_service.counters",
    "reserve_platform_ai_call": "app.services.usage_service.counters",
}

DOCUMENT_OWNERSHIP = {
    "ExtractedPage": "app.services.document_processing.extraction",
    "extract_text": "app.services.document_processing.extraction",
    "_decode": "app.services.document_processing.extraction",
    "_extract_text": "app.services.document_processing.extraction",
    "_extract_csv": "app.services.document_processing.extraction",
    "_extract_pdf": "app.services.document_processing.extraction",
    "_extract_docx": "app.services.document_processing.extraction",
    "_extract_xlsx": "app.services.document_processing.extraction",
    "_extract_pptx": "app.services.document_processing.extraction",
    "_extract_json": "app.services.document_processing.extraction",
    "_extract_html": "app.services.document_processing.extraction",
    "normalize": "app.services.document_processing.chunking",
    "Chunk": "app.services.document_processing.chunking",
    "_detect_section": "app.services.document_processing.chunking",
    "chunk_pages": "app.services.document_processing.chunking",
    "compute_checksum": "app.services.document_processing.text_analysis",
    "summarize_text": "app.services.document_processing.text_analysis",
    "derive_questions": "app.services.document_processing.text_analysis",
    "_embed_chunks": "app.services.document_processing.pipeline",
    "process_document": "app.services.document_processing.pipeline",
    "_run_pipeline": "app.services.document_processing.pipeline",
}

PACKAGES = [
    (auth_service, AUTH_OWNERSHIP),
    (usage_service, USAGE_OWNERSHIP),
    (document_processing, DOCUMENT_OWNERSHIP),
]


@pytest.mark.parametrize(
    "package,ownership", PACKAGES, ids=lambda value: getattr(value, "__name__", "map")
)
def test_split_ownership_and_reexport_identity(package, ownership) -> None:
    # conftest stubs these on the package and lookup submodules for
    # every test; ownership is pinned on the real functions it keeps.
    real = {
        "reserve_metered": conftest.REAL_RESERVE_METERED,
        "settle_metered": conftest.REAL_SETTLE_METERED,
        "reserve_counter": conftest.REAL_RESERVE_COUNTER,
    }
    for name, module_name in ownership.items():
        owner = importlib.import_module(module_name)
        # Defined in the owning submodule...
        assert real.get(name, getattr(owner, name)).__module__ == module_name
        # ...and re-exported by identity from the package, so every
        # pre-split import path keeps working.
        assert getattr(package, name) is getattr(owner, name)
        assert name in package.__all__


def test_auth_service_reexports_shared_dependencies() -> None:
    assert auth_service.settings is settings
    assert auth_service.UserRepository is UserRepository
    assert auth_service.get_shared_cache is get_shared_cache


def test_usage_registry_mutations_ran_at_import() -> None:
    # ai_cost_* and ai_tokens_daily are registered by module-level
    # assignments in common/reservations; importing the package must
    # have executed both.
    assert {
        "ai_messages",
        "ai_tokens",
        "ai_tokens_daily",
        "ai_cost_micro_usd_daily",
        "ai_cost_micro_usd",
    } <= set(usage_service.METERED_METRICS)
    assert usage_service.METERED_METRICS["ai_tokens_daily"]["default_limit"] == (
        usage_service.DEFAULT_DAILY_AI_TOKENS
    )


def test_document_processing_constants_reexported() -> None:
    from app.services.document_processing import chunking

    assert document_processing.TARGET_CHUNK_CHARS is chunking.TARGET_CHUNK_CHARS
    assert document_processing.CHUNK_OVERLAP_CHARS is chunking.CHUNK_OVERLAP_CHARS
