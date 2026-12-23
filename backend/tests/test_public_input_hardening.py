"""Public input hardening: bad signatures are 401s, payloads are bounded."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.contact.routes import ContactIn
from app.schemas.widget import (
    WidgetChatRequest,
    WidgetEventRequest,
    WidgetLeadRequest,
)
from app.services.channels.adapters import verify_meta_signature
from app.services.marketing.unsubscribe import (
    InvalidUnsubscribeToken,
    parse_unsubscribe_token,
)


def test_non_ascii_meta_signature_fails_closed_not_500() -> None:
    assert verify_meta_signature("secret", b"{}", "sha256=é") is False
    assert verify_meta_signature("secret", b"{}", "sha256=" + "0" * 64) is False


def test_non_ascii_unsubscribe_token_is_invalid_not_500() -> None:
    with pytest.raises(InvalidUnsubscribeToken):
        parse_unsubscribe_token("é.é")


def test_widget_lead_fields_capped_at_column_lengths() -> None:
    with pytest.raises(ValidationError):
        WidgetLeadRequest(public_key="k", visitor_id="v", name="x" * 161)
    with pytest.raises(ValidationError):
        WidgetLeadRequest(public_key="k", visitor_id="v", phone="1" * 41)
    with pytest.raises(ValidationError):
        WidgetLeadRequest(public_key="k", visitor_id="v", message="x" * 4001)
    ok = WidgetLeadRequest(public_key="k", visitor_id="v", name="Asha", phone="123")
    assert ok.name == "Asha"


def test_widget_event_metadata_bounded() -> None:
    with pytest.raises(ValidationError):
        WidgetEventRequest(public_key="k", event="view", metadata={"blob": "x" * 5000})
    with pytest.raises(ValidationError):
        WidgetEventRequest(
            public_key="k", event="view", metadata={str(i): i for i in range(21)}
        )
    ok = WidgetEventRequest(public_key="k", event="view", metadata={"page": "/"})
    assert ok.metadata == {"page": "/"}


def test_widget_chat_user_context_bounded() -> None:
    with pytest.raises(ValidationError):
        WidgetChatRequest(
            public_key="k",
            visitor_id="v",
            message="hi",
            user_context={"blob": "x" * 5000},
        )


def test_contact_fields_capped() -> None:
    with pytest.raises(ValidationError):
        ContactIn(name="x" * 161, email="a@example.com", message="hi")
    with pytest.raises(ValidationError):
        ContactIn(name="Asha", email="a@example.com", message="x" * 4001)
    with pytest.raises(ValidationError):
        ContactIn(name="Asha", email="a@example.com", message="hi", type="x" * 21)
