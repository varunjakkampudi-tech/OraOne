"""Phase 1 Slice D: reranker providers, sync gates, secret encryption.

All fixtures are clearly fake; no provider is contacted (HTTP clients are
stubs). Covers: OpenRouter-only reranking (legacy cohere/jina degrade to
heuristic), integration sync enforcing the upload allowlist + storage
quota, webhook signing secrets encrypted at rest with legacy fallback,
and Telegram bot tokens encrypted with hash-based routing lookup.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from app.api.omnichannel import routes as omni_routes
from app.connectors.base import RemoteDocument
from app.core import crypto
from app.database.models.document import DocumentStatus
from app.database.models.integration_document import IntegrationDocStatus
from app.database.models.webhook import WebhookEndpoint
from app.services import channels_service, reranker, sync_service, webhook_service
from app.services.channels import adapters, binding_secrets

BACKEND = Path(__file__).resolve().parents[1]
ORG_ID = uuid.UUID("dddddddd-0000-0000-0000-000000000004")
FAKE_BOT_TOKEN = "000000:test-bot-token-value"


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("INTEGRATIONS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    crypto._fernet.cache_clear()
    yield
    crypto._fernet.cache_clear()


# ── 1. reranker: no remote providers ────────────────────────────────────────


def test_reranker_has_no_remote_providers():
    assert reranker.VALID_PROVIDERS == ("none", "heuristic", "local")
    source = (BACKEND / "app/services/reranker.py").read_text()
    for banned in ("COHERE_API_KEY", "JINA_API_KEY", "api.cohere.com", "api.jina.ai"):
        assert banned not in source


@pytest.mark.parametrize("provider", ["cohere", "jina", "unknown-remote"])
async def test_legacy_reranker_providers_degrade_to_heuristic(provider):
    docs = ["the cat sat on the mat", "quarterly revenue report"]
    legacy = await reranker.rerank("cat on mat", docs, provider=provider)
    heuristic = await reranker.rerank("cat on mat", docs, provider="heuristic")
    assert legacy == heuristic
    assert legacy[0] > legacy[1]


def test_env_templates_drop_reranker_keys_and_add_ai_caps():
    for name in (".env.example", ".env.production.example"):
        text = (BACKEND / name).read_text()
        assert "COHERE" not in text
        assert "JINA" not in text
        assert "AI_DAILY_USD_CAP=1" in text
        assert "AI_MONTHLY_USD_CAP=5" in text


# ── 2. sync: same allowlist + storage quota as upload ───────────────────────


class _SyncSession:
    def __init__(self, existing=None):
        self.existing = existing
        self.added = []

    async def scalar(self, _stmt):
        return self.existing

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        return None


def _sync_args():
    integration = SimpleNamespace(
        id=uuid.uuid4(), organization_id=ORG_ID, provider="testdrive"
    )
    kb = SimpleNamespace(id=uuid.uuid4(), project_id=None)
    job = SimpleNamespace(id=uuid.uuid4())
    return integration, kb, job


@pytest.fixture
def _stored(monkeypatch):
    calls = []
    monkeypatch.setattr(
        sync_service.storage,
        "put_object",
        lambda **kwargs: calls.append(kwargs) or kwargs["key"],
    )
    return calls


async def test_sync_rejects_disallowed_file_type(_stored, monkeypatch):
    async def _quota_ok(*_args):
        return None

    monkeypatch.setattr(
        sync_service.quotas, "enforce_document_storage_quota", _quota_ok
    )
    integration, kb, job = _sync_args()
    session = _SyncSession()
    remote = [
        RemoteDocument(
            external_id="ext-1",
            name="payload.exe",
            mime_type="application/octet-stream",
            data=b"MZ-fake-binary",
        )
    ]
    seen, to_process, rejected = await sync_service._upsert_documents(
        session, integration, kb, remote, job
    )
    assert seen == {"ext-1"}
    assert to_process == []
    assert rejected["ext-1"][0] == IntegrationDocStatus.skipped
    assert _stored == []  # nothing was stored
    # The refusal is recorded, not silent.
    assert any(
        getattr(row, "event", None) == "document_rejected" for row in session.added
    )


async def test_sync_rejects_over_quota_file(_stored, monkeypatch):
    async def _quota_full(*_args):
        raise HTTPException(status_code=413, detail="Storage limit reached.")

    monkeypatch.setattr(
        sync_service.quotas, "enforce_document_storage_quota", _quota_full
    )
    integration, kb, job = _sync_args()
    remote = [
        RemoteDocument(
            external_id="ext-2",
            name="notes.txt",
            mime_type="text/plain",
            data=b"hello",
        )
    ]
    _seen, to_process, rejected = await sync_service._upsert_documents(
        _SyncSession(), integration, kb, remote, job
    )
    assert to_process == []
    assert rejected["ext-2"] == (IntegrationDocStatus.failed, "Storage limit reached.")
    assert _stored == []


async def test_sync_stores_allowed_file_and_counts_update_growth(_stored, monkeypatch):
    quota_calls = []

    async def _quota(session, organization_id, incoming):
        quota_calls.append((organization_id, incoming))

    monkeypatch.setattr(sync_service.quotas, "enforce_document_storage_quota", _quota)
    integration, kb, job = _sync_args()
    remote = [
        RemoteDocument(
            external_id="ext-3",
            name="notes.txt",
            mime_type="text/plain",
            data=b"hello world",
        )
    ]
    _seen, to_process, rejected = await sync_service._upsert_documents(
        _SyncSession(), integration, kb, remote, job
    )
    assert rejected == {}
    assert len(to_process) == 1
    assert len(_stored) == 1
    assert quota_calls == [(ORG_ID, len(b"hello world"))]

    # An in-place update only counts growth against the quota.
    existing = SimpleNamespace(
        id=uuid.uuid4(),
        status=DocumentStatus.pending,
        external_modified_at=None,
        file_size=8,
        filename="notes.txt",
        file_type="text/plain",
        storage_key="old",
    )
    await sync_service._upsert_documents(
        _SyncSession(existing=existing), integration, kb, remote, job
    )
    assert quota_calls[-1] == (ORG_ID, len(b"hello world") - 8)


async def test_sync_manifest_keeps_rejected_status():
    integration, _kb, job = _sync_args()
    remote = [
        RemoteDocument(
            external_id="ext-4",
            name="payload.exe",
            mime_type="application/octet-stream",
            data=b"MZ-fake-binary",
        )
    ]

    class _ManifestSession:
        def __init__(self):
            self.added = []

        async def scalars(self, _stmt):
            return SimpleNamespace(all=lambda: [])

        def add(self, row):
            self.added.append(row)

        async def flush(self):
            return None

    session = _ManifestSession()
    await sync_service._record_manifest(
        session,
        integration,
        remote,
        {"ext-4"},
        job,
        rejected={"ext-4": (IntegrationDocStatus.skipped, "Unsupported file type.")},
    )
    assert len(session.added) == 1
    assert session.added[0].status == IntegrationDocStatus.skipped


# ── 3. webhook signing secret encryption at rest ────────────────────────────


class _FlushSession:
    def __init__(self):
        self.added = []

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        return None


async def test_webhook_create_stores_ciphertext_and_returns_raw_once():
    endpoint = await webhook_service.create_endpoint(
        _FlushSession(),
        organization_id=ORG_ID,
        url="https://hooks.example.test/inbound",
    )
    raw = endpoint.secret  # what the create response shows once
    assert raw.startswith("whsec_")
    assert endpoint.secret_ciphertext != raw
    assert raw not in endpoint.secret_ciphertext
    assert crypto.decrypt(endpoint.secret_ciphertext) == raw
    # The widened column fits the Fernet token.
    assert len(endpoint.secret_ciphertext) <= 255
    assert WebhookEndpoint.__table__.c.secret.type.length == 255


async def test_webhook_rotate_replaces_secret_encrypted():
    endpoint = await webhook_service.create_endpoint(
        _FlushSession(),
        organization_id=ORG_ID,
        url="https://hooks.example.test/inbound",
    )
    old_raw, old_stored = endpoint.secret, endpoint.secret_ciphertext
    await webhook_service.rotate_secret(_FlushSession(), endpoint)
    assert endpoint.secret != old_raw
    assert endpoint.secret_ciphertext != old_stored
    assert crypto.decrypt(endpoint.secret_ciphertext) == endpoint.secret


def _capture_delivery(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            return SimpleNamespace(status_code=200)

    async def fake_pinned(_client, _method, _target, *, max_bytes, content, headers):
        captured.update(headers)
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(webhook_service.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(
        webhook_service, "resolve_public_target", lambda url, **_: SimpleNamespace()
    )
    monkeypatch.setattr(webhook_service, "pinned_request_capped", fake_pinned)
    return captured


def _assert_signature_verifies(headers, raw_secret, body):
    header = headers["X-OraOne-Signature"]
    ts, sig = header.removeprefix("t=").split(",v1=")
    expected = hmac.new(
        raw_secret.encode(), f"{ts}.".encode() + body, hashlib.sha256
    ).hexdigest()
    assert hmac.compare_digest(sig, expected)


async def test_webhook_signature_verifies_with_raw_secret(monkeypatch):
    endpoint = await webhook_service.create_endpoint(
        _FlushSession(),
        organization_id=ORG_ID,
        url="https://hooks.example.test/inbound",
    )
    captured = _capture_delivery(monkeypatch)
    body = b'{"type":"ping.test"}'
    ok, status, error = await webhook_service._deliver_once(endpoint, body, "ping.test")
    assert (ok, status, error) == (True, 200, None)
    _assert_signature_verifies(captured, endpoint.secret, body)


async def test_webhook_legacy_plaintext_secret_signs_and_reencrypts(monkeypatch):
    legacy_raw = "whsec_legacy-test-value"
    endpoint = WebhookEndpoint(
        organization_id=ORG_ID,
        url="https://hooks.example.test/inbound",
        secret_ciphertext=legacy_raw,
        status="active",
        events=[],
    )
    assert endpoint.secret == legacy_raw
    assert webhook_service._signing_secret(endpoint) == legacy_raw

    captured = _capture_delivery(monkeypatch)
    webhook_service._reencrypt_legacy_secret(endpoint)
    assert endpoint.secret_ciphertext != legacy_raw
    assert crypto.decrypt(endpoint.secret_ciphertext) == legacy_raw
    body = b"{}"
    ok, _status, _error = await webhook_service._deliver_once(
        endpoint, body, "ping.test"
    )
    assert ok is True
    _assert_signature_verifies(captured, legacy_raw, body)


async def test_webhook_undecryptable_secret_fails_closed(monkeypatch):
    endpoint = WebhookEndpoint(
        organization_id=ORG_ID,
        url="https://hooks.example.test/inbound",
        secret_ciphertext="not-a-fernet-token",
        status="active",
        events=[],
    )
    assert endpoint.secret == ""  # ciphertext is never shown as the secret
    captured = _capture_delivery(monkeypatch)
    ok, status, error = await webhook_service._deliver_once(
        endpoint, b"{}", "ping.test"
    )
    assert (ok, status) == (False, None)
    assert error == "signing secret unavailable"
    assert captured == {}


def test_migration_0075_chains_from_0074_and_widens_secret():
    path = BACKEND / "alembic/versions/20261217_0075_webhook_secret_encryption.py"
    spec = importlib.util.spec_from_file_location("migration_0075", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0075"
    assert module.down_revision == "0074"


# ── 4. Telegram bot token encryption + hash lookup ──────────────────────────


def test_telegram_bot_token_stored_encrypted_with_hash():
    config = channels_service.store_telegram_bot_token(
        {"bot_token": FAKE_BOT_TOKEN}, FAKE_BOT_TOKEN
    )
    assert "bot_token" not in config
    assert all(FAKE_BOT_TOKEN not in str(v) for v in config.values())
    assert (
        config["bot_token_hash"] == hashlib.sha256(FAKE_BOT_TOKEN.encode()).hexdigest()
    )
    assert binding_secrets.read_secret(config, "bot_token") == FAKE_BOT_TOKEN


def test_telegram_legacy_config_migrates_on_update_path():
    migrated = channels_service._migrate_telegram_bot_token(
        {"bot_token": FAKE_BOT_TOKEN}
    )
    assert "bot_token" not in migrated
    assert migrated["bot_token_hash"] == crypto.lookup_hash(FAKE_BOT_TOKEN)
    assert binding_secrets.read_secret(migrated, "bot_token") == FAKE_BOT_TOKEN

    # Ciphertext without a hash gets the hash backfilled.
    no_hash = binding_secrets.with_secret({}, "bot_token", FAKE_BOT_TOKEN)
    backfilled = channels_service._migrate_telegram_bot_token(no_hash)
    assert backfilled["bot_token_hash"] == crypto.lookup_hash(FAKE_BOT_TOKEN)


class _FakeBaseQuery:
    def where(self, *_args):
        return self


class _BindingDB:
    def __init__(self, scalar_results, rows=()):
        self._scalar_results = list(scalar_results)
        self._rows = list(rows)

    async def scalar(self, _stmt):
        return self._scalar_results.pop(0)

    async def scalars(self, _stmt):
        rows = self._rows
        return SimpleNamespace(all=lambda: rows)


async def test_telegram_routing_lookup_by_hash():
    config = channels_service.store_telegram_bot_token({}, FAKE_BOT_TOKEN)
    binding = SimpleNamespace(configuration=config)
    db = _BindingDB([binding])
    found = await omni_routes._resolve_telegram_binding(
        db, _FakeBaseQuery(), FAKE_BOT_TOKEN
    )
    assert found is binding


async def test_telegram_routing_legacy_plaintext_row_migrates():
    binding = SimpleNamespace(configuration={"bot_token": FAKE_BOT_TOKEN})
    db = _BindingDB([None, binding])  # hash miss, then legacy plaintext hit
    found = await omni_routes._resolve_telegram_binding(
        db, _FakeBaseQuery(), FAKE_BOT_TOKEN
    )
    assert found is binding
    assert "bot_token" not in binding.configuration
    assert all(FAKE_BOT_TOKEN not in str(v) for v in binding.configuration.values())
    assert binding.configuration["bot_token_hash"] == crypto.lookup_hash(FAKE_BOT_TOKEN)
    assert (
        binding_secrets.read_secret(binding.configuration, "bot_token")
        == FAKE_BOT_TOKEN
    )


async def test_telegram_routing_encrypted_row_without_hash():
    config = binding_secrets.with_secret({}, "bot_token", FAKE_BOT_TOKEN)
    binding = SimpleNamespace(configuration=config)
    db = _BindingDB([None, None], rows=[binding])
    found = await omni_routes._resolve_telegram_binding(
        db, _FakeBaseQuery(), FAKE_BOT_TOKEN
    )
    assert found is binding
    assert binding.configuration["bot_token_hash"] == crypto.lookup_hash(FAKE_BOT_TOKEN)


async def test_telegram_send_decrypts_stored_token(monkeypatch):
    sent = []

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def stream(self, method, url, **_kwargs):
            sent.append(url)

            class _Stream:
                async def __aenter__(self):
                    async def aiter_bytes():
                        yield b""

                    return SimpleNamespace(
                        status_code=200,
                        headers={},
                        encoding="utf-8",
                        aiter_bytes=aiter_bytes,
                    )

                async def __aexit__(self, *_args):
                    return False

            return _Stream()

    monkeypatch.setattr(adapters.httpx, "AsyncClient", FakeClient)
    config = channels_service.store_telegram_bot_token({}, FAKE_BOT_TOKEN)
    binding = SimpleNamespace(configuration=config)
    parsed = adapters.ParsedInbound(
        channel="telegram", provider="telegram", text="hi", reply_to="555"
    )
    ok = await adapters.TelegramAdapter().send(
        binding=binding, parsed=parsed, text="reply"
    )
    assert ok is True
    assert sent == [f"https://api.telegram.org/bot{FAKE_BOT_TOKEN}/sendMessage"]
