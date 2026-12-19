"""Workflow engine (Phase 11).

Executes a workflow's steps sequentially, threading a mutable ``context``
dict of variables between them. Each step reads its config (with
``{{var}}`` interpolation against the context), does its work, and writes
an output variable back into the context for downstream steps.

Runs in its own ``AsyncSession`` so it's safe to launch from FastAPI
``BackgroundTasks``. Every row it writes is stamped with the workflow's
``organization_id``.

Step types
----------
* ``ai_prompt``     — call the LLM with a templated prompt
* ``ai_classify``   — classify text into one of N categories (JSON)
* ``ai_extract``    — extract structured fields into JSON
* ``ai_summarize``  — summarise text
* ``ai_sentiment``  — positive / negative / neutral
* ``ai_translate``  — translate to a target language
* ``kb_query``      — RAG retrieval from the org's knowledge bases
* ``agent_run``     — run one of the org's configured agents
* ``transform``     — render a template into a new variable
* ``condition``     — stop the run unless a predicate holds
* ``approval``      — pause for a human decision (resumes via the API)
* ``notification``  — record a notification (log sink for now)
* ``delay``         — durable wait: persisted and resumed by the scheduler, never slept
* ``send_message``  — outbound message on the lead's channel (stored as notification);
  consent is checked first, then the message goes through the org's enabled
  channel binding (see ``workflow_senders``). Unconfigured channels fail with a reason.
* ``create_task``   — task record linked to the lead (stored as transform)
* ``webhook``       — outbound HTTP POST (http/https only)

Each step also supports ``retry`` (extra attempts) and
``continue_on_error`` (don't fail the whole run) in its config.
The implementation lives in the ``app.services.workflow`` package
(common, ai_steps, basic_steps, webhook, outbound, runner, scheduling);
this module re-exports its names so existing imports keep working.
"""

from __future__ import annotations

from app.core.config import settings
from app.providers import get_provider
from app.services import model_router_service, rag_service, usage_service
from app.services.workflow.ai_steps import (
    _chat,
    _parse_json,
    _step_agent_run,
    _step_ai_classify,
    _step_ai_extract,
    _step_ai_prompt,
    _step_ai_sentiment,
    _step_ai_summarize,
    _step_ai_translate,
    _step_kb_query,
)
from app.services.workflow.basic_steps import (
    _step_condition,
    _step_create_task,
    _step_notification,
    _step_transform,
)
from app.services.workflow.common import (
    _MAX_OUTPUT_CHARS,
    _MAX_RETRIES,
    _MAX_RETRY_DELAY,
    _MAX_WAIT_SECONDS,
    _TEMPLATE_RE,
    ACTION_STEP_TYPES,
    StepFailed,
    StepSkipped,
    _as_float,
    _describe_seconds,
    _lead_view,
    _maker,
    _needs_lead,
    _Outcome,
    _render,
    _render_context,
    _safe_json,
    _type_value,
    _utcnow,
    _wait_is_due,
    _wait_seconds,
    lead_lookup_stmt,
    log,
    normalise_step_type,
)
from app.services.workflow.outbound import (
    _CONSENT_STATES,
    _INSTAGRAM_ID_KEY,
    _OUTBOUND_SENDERS,
    _PRIVATE_CHANNEL_FIELDS,
    OutboundSender,
    _attempts_last_24h,
    _consent_decision,
    _last_inbound_at,
    _outbound_channel,
    _policy_consent,
    _recipient_for,
    _step_send_message,
    ensure_default_senders,
    get_outbound_sender,
    register_outbound_sender,
    unregister_outbound_sender,
)
from app.services.workflow.runner import (
    _attempt_step,
    _audit_run,
    _claim_awaiting_approval,
    _claim_queued_run,
    _finalize,
    _load,
    _load_lead,
    _mark_run_failed,
    _may_have_been_dispatched,
    _pause_for_wait,
    _resume,
    _run_loop,
    _run_step,
    _skip_remaining,
    _start,
    execute_run,
    resume_run,
)
from app.services.workflow.scheduling import (
    INTERRUPTED_REASON,
    INTERRUPTED_RUN_AFTER,
    _resume_wait,
    reap_interrupted_runs,
    resume_due_waits,
)
from app.services.workflow.webhook import (
    _WEBHOOK_LOCAL_HOST,
    _WEBHOOK_TIMEOUT_SECONDS,
    _assert_public_webhook_target,
    _is_blocked_address,
    _is_development,
    _step_webhook,
)

__all__ = [
    "ACTION_STEP_TYPES",
    "INTERRUPTED_REASON",
    "INTERRUPTED_RUN_AFTER",
    "OutboundSender",
    "StepFailed",
    "StepSkipped",
    "_CONSENT_STATES",
    "_INSTAGRAM_ID_KEY",
    "_MAX_OUTPUT_CHARS",
    "_MAX_RETRIES",
    "_MAX_RETRY_DELAY",
    "_MAX_WAIT_SECONDS",
    "_OUTBOUND_SENDERS",
    "_PRIVATE_CHANNEL_FIELDS",
    "_TEMPLATE_RE",
    "_WEBHOOK_LOCAL_HOST",
    "_WEBHOOK_TIMEOUT_SECONDS",
    "_Outcome",
    "_as_float",
    "_assert_public_webhook_target",
    "_attempt_step",
    "_attempts_last_24h",
    "_audit_run",
    "_chat",
    "_claim_awaiting_approval",
    "_claim_queued_run",
    "_consent_decision",
    "_describe_seconds",
    "_finalize",
    "_is_blocked_address",
    "_is_development",
    "_last_inbound_at",
    "_lead_view",
    "_load",
    "_load_lead",
    "_maker",
    "_mark_run_failed",
    "_may_have_been_dispatched",
    "_needs_lead",
    "_outbound_channel",
    "_parse_json",
    "_pause_for_wait",
    "_policy_consent",
    "_recipient_for",
    "_render",
    "_render_context",
    "_resume",
    "_resume_wait",
    "_run_loop",
    "_run_step",
    "_safe_json",
    "_skip_remaining",
    "_start",
    "_step_agent_run",
    "_step_ai_classify",
    "_step_ai_extract",
    "_step_ai_prompt",
    "_step_ai_sentiment",
    "_step_ai_summarize",
    "_step_ai_translate",
    "_step_condition",
    "_step_create_task",
    "_step_kb_query",
    "_step_notification",
    "_step_send_message",
    "_step_transform",
    "_step_webhook",
    "_type_value",
    "_utcnow",
    "_wait_is_due",
    "_wait_seconds",
    "ensure_default_senders",
    "execute_run",
    "get_outbound_sender",
    "get_provider",
    "lead_lookup_stmt",
    "log",
    "model_router_service",
    "normalise_step_type",
    "rag_service",
    "reap_interrupted_runs",
    "register_outbound_sender",
    "resume_due_waits",
    "resume_run",
    "settings",
    "unregister_outbound_sender",
    "usage_service",
]
