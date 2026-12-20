"""AI Chat & Agent Runtime API (Phase 8).

Mounted at ``/api/conversations`` — distinct from the CRM-oriented
``/api/v2/conversations`` surface from Phase 5. These endpoints power the
end-user chat experience: thread CRUD, message send (which invokes the
agent runtime), and live SSE streaming.

Isolation model
---------------
Every conversation here is an *owned* AI chat thread: it carries both an
``organization_id`` (tenant boundary) and a ``user_id`` (owner). Reads
and writes require BOTH to match the caller, so there is no cross-tenant
*and* no cross-user leakage.
"""

from fastapi import APIRouter

from app.api.chat import conversations, messages
from app.api.chat.conversations import (
    assign_conversation,
    create_conversation,
    delete_conversation,
    disable_share,
    enable_share,
    export_conversation,
    get_conversation,
    list_conversations,
    patch_conversation,
    rename_conversation,
)
from app.api.chat.helpers import _audit, _load_thread, _msg_out, _visible_to, log
from app.api.chat.messages import (
    _persist_user_message,
    _provider_http_error,
    _sse,
    _text_chunks,
    list_messages,
    regenerate_last,
    send_message,
    stream_message,
    suggested_questions,
)

router = APIRouter(tags=["chat"])
router.include_router(conversations.router)
router.include_router(messages.router)

__all__ = [
    "_audit",
    "_load_thread",
    "_msg_out",
    "_persist_user_message",
    "_provider_http_error",
    "_sse",
    "_text_chunks",
    "_visible_to",
    "assign_conversation",
    "create_conversation",
    "delete_conversation",
    "disable_share",
    "enable_share",
    "export_conversation",
    "get_conversation",
    "list_conversations",
    "list_messages",
    "log",
    "patch_conversation",
    "regenerate_last",
    "rename_conversation",
    "router",
    "send_message",
    "stream_message",
    "suggested_questions",
]
