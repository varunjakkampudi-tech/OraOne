"""Webhook registration must match the documented contract.

Unknown event names are rejected (never silently dropped into the
empty-list-means-all-events state), endpoints must be HTTPS, and the
test delivery carries its body id in the delivery header.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas import webhooks as webhook_schemas
from app.schemas.webhooks import WebhookCreateRequest, WebhookUpdateRequest
from app.services import webhook_service

REPO = Path(__file__).resolve().parents[2]


def test_create_rejects_unknown_event_name():
    with pytest.raises(ValidationError, match="Unknown webhook event"):
        WebhookCreateRequest(url="https://example.com/hook", events=["lead.generatd"])


def test_update_rejects_unknown_event_name():
    with pytest.raises(ValidationError, match="Unknown webhook event"):
        WebhookUpdateRequest(events=["conversation.created", "bogus.event"])


def test_create_accepts_known_and_empty_event_lists(monkeypatch):
    # example.com resolves to a documentation/reserved address, so stub
    # the public-address check; this test is about event validation.
    monkeypatch.setattr(
        webhook_schemas, "resolve_public_addresses", lambda host, port: []
    )
    known = WebhookCreateRequest(
        url="https://example.com/hook", events=["lead.generated"]
    )
    assert known.events == ["lead.generated"]
    # Explicitly empty still means "all events" at delivery time.
    empty = WebhookCreateRequest(url="https://example.com/hook", events=[])
    assert empty.events == []


def test_normalize_events_raises_instead_of_dropping():
    with pytest.raises(ValueError, match="Unknown webhook event"):
        webhook_service._normalize_events(["typo.event"])
    assert webhook_service._normalize_events(["lead.generated"]) == ["lead.generated"]
    assert webhook_service._normalize_events([]) == []


def test_create_and_update_reject_plain_http():
    with pytest.raises(ValidationError, match="https"):
        WebhookCreateRequest(url="http://example.com/hook")
    with pytest.raises(ValidationError, match="https"):
        WebhookUpdateRequest(url="http://example.com/hook")


@pytest.mark.asyncio
async def test_send_test_delivery_header_matches_body_id(monkeypatch):
    captured: dict = {}

    async def fake_deliver_once(endpoint, body, event, *, delivery_id=None):
        captured["event"] = event
        captured["delivery_id"] = delivery_id
        return True, 200, None

    monkeypatch.setattr(webhook_service, "_deliver_once", fake_deliver_once)
    monkeypatch.setattr(
        webhook_service, "_reencrypt_legacy_secret", lambda endpoint: None
    )
    endpoint = SimpleNamespace(
        id=uuid.uuid4(), organization_id=uuid.uuid4(), url="https://example.com/h"
    )

    class FakeSession:
        def add(self, obj):
            captured["delivery"] = obj

        async def flush(self):
            return None

    delivery = await webhook_service.send_test(FakeSession(), endpoint)
    assert captured["event"] == "ping.test"
    assert captured["delivery_id"] == delivery.payload["id"]


def test_docs_do_not_claim_only_two_events_or_fifteen_minute_cap():
    system = (REPO / "docs" / "architecture" / "SYSTEM.md").read_text()
    assert "Only two webhook events are emitted" not in system
    assert "workflow_finished" not in system
    public_docs = (REPO / "src" / "content" / "site" / "docs.ts").read_text()
    assert "up to 15 minutes" not in public_docs
    assert "ping.test" in public_docs
    # The Pages preview must not claim the production domain.
    assert not (REPO / "public" / "CNAME").exists()
