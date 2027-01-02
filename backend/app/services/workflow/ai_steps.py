"""AI-backed workflow steps: prompt, classify, extract, summarise,
sentiment, translate, knowledge-base query and agent run.

All model calls go through :func:`_chat`, which routes the requested model
through the organisation's allowlist and reserves the call against the
daily AI budget before it is made.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.workflow import Workflow
from app.middleware.org_context import OrgContext
from app.providers import DEFAULT_MODEL, get_provider
from app.providers.base import AIProviderError, ChatMessage
from app.services import model_router_service, rag_service, usage_service
from app.services.agent_runtime import AgentRuntime
from app.services.workflow.common import _MAX_OUTPUT_CHARS, _render


async def _chat(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    system: str,
    user: str,
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
) -> str:
    """One metered, allowlisted model call for an AI workflow step.

    The step config may *request* a model, but the router resolves it
    against the org's plan allowlist, and the call is reserved against the
    daily message/token/USD caps before it is made. Budget exhaustion
    fails the step honestly instead of spending uncounted.
    """
    messages: list[ChatMessage] = []
    if system:
        messages.append(ChatMessage(role="system", content=system))
    messages.append(ChatMessage(role="user", content=user))
    pinned = model_router_service.forced_model()
    if pinned:
        model = pinned
    else:
        model = await model_router_service.resolve(
            session,
            workflow.organization_id,
            str(cfg.get("model") or DEFAULT_MODEL),
        )
    try:
        out_tokens = int(cfg.get("max_tokens", max_tokens))
    except (TypeError, ValueError):
        out_tokens = max_tokens
    out_tokens = max(1, min(out_tokens, 4096))
    reservation = await usage_service.reserve_ai_call(
        session,
        workflow.organization_id,
        model=model,
        prompt_tokens=usage_service.estimate_prompt_tokens(messages),
        max_output_tokens=out_tokens,
        purpose="workflow",
    )
    if reservation is None:
        raise RuntimeError(
            "AI allowance exhausted for this organization; step not run."
        )
    provider = get_provider()
    try:
        resp = await provider.chat(
            messages,
            model=model,
            temperature=float(cfg.get("temperature", temperature)),
            max_tokens=out_tokens,
        )
    except AIProviderError as exc:
        await usage_service.refund_ai_call(session, reservation)
        raise RuntimeError(f"AI provider error ({exc.code}): {exc}") from exc
    except Exception:
        await usage_service.refund_ai_call(session, reservation)
        raise
    await usage_service.settle_ai_call(
        session, reservation, **usage_service.settle_from_response(reservation, resp)
    )
    return (resp.content or "")[:_MAX_OUTPUT_CHARS]


def _parse_json(text: str) -> Any:
    """Best-effort JSON extraction from an LLM response."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"(\{.*\}|\[.*\])", s, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                return None
    return None


async def _step_ai_prompt(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    prompt = _render(str(cfg.get("prompt", "")), context).strip()
    if not prompt:
        raise ValueError("ai_prompt step requires a 'prompt'.")
    system = _render(str(cfg.get("system", "")), context).strip()
    text = await _chat(session, workflow, cfg, system, prompt, temperature=0.7)
    out_var = str(cfg.get("output_var") or "ai_output")
    context[out_var] = text
    return {"text": text, "output_var": out_var}


async def _step_ai_classify(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    text_in = _render(str(cfg.get("input", cfg.get("text", ""))), context).strip()
    if not text_in:
        raise ValueError("ai_classify step requires 'input' text.")
    categories = cfg.get("categories") or []
    if isinstance(categories, str):
        categories = [c.strip() for c in categories.split(",") if c.strip()]
    if not categories:
        raise ValueError("ai_classify step requires 'categories'.")
    cats = ", ".join(str(c) for c in categories)
    system = (
        "You are a precise text classifier. Choose exactly one category from the "
        "allowed list. Respond ONLY with JSON: "
        '{"category": <one of the list>, "confidence": <0-1>, "reason": <short>}.'
    )
    user = f"Allowed categories: {cats}\n\nText:\n{text_in}"
    raw = await _chat(session, workflow, cfg, system, user)
    parsed = _parse_json(raw) or {}
    category = str(parsed.get("category") or "").strip()
    if category not in [str(c) for c in categories]:
        # Fall back to the closest literal match found in the response.
        category = next(
            (str(c) for c in categories if str(c).lower() in raw.lower()),
            str(categories[0]),
        )
    out_var = str(cfg.get("output_var") or "classification")
    context[out_var] = category
    return {
        "text": category,
        "category": category,
        "confidence": parsed.get("confidence"),
        "reason": parsed.get("reason"),
        "output_var": out_var,
    }


async def _step_ai_extract(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    text_in = _render(str(cfg.get("input", cfg.get("text", ""))), context).strip()
    if not text_in:
        raise ValueError("ai_extract step requires 'input' text.")
    fields = cfg.get("fields") or []
    if isinstance(fields, str):
        fields = [f.strip() for f in fields.split(",") if f.strip()]
    if not fields:
        raise ValueError("ai_extract step requires 'fields'.")
    keys = ", ".join(str(f) for f in fields)
    system = (
        "Extract the requested fields from the text. Respond ONLY with a JSON "
        "object whose keys are exactly the requested field names. Use null when a "
        "field is not present."
    )
    user = f"Fields: {keys}\n\nText:\n{text_in}"
    raw = await _chat(session, workflow, cfg, system, user)
    data = _parse_json(raw)
    if not isinstance(data, dict):
        data = {}
    out_var = str(cfg.get("output_var") or "extracted")
    context[out_var] = data
    # Also surface individual fields for easy templating.
    for f in fields:
        context[str(f)] = data.get(str(f))
    return {
        "text": json.dumps(data, ensure_ascii=False),
        "data": data,
        "output_var": out_var,
    }


async def _step_ai_summarize(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    text_in = _render(str(cfg.get("input", cfg.get("text", ""))), context).strip()
    if not text_in:
        raise ValueError("ai_summarize step requires 'input' text.")
    max_words = int(cfg.get("max_words", 120) or 120)
    system = (
        f"Summarise the text in at most {max_words} words. Be faithful and concise."
    )
    text = await _chat(session, workflow, cfg, system, text_in)
    out_var = str(cfg.get("output_var") or "summary")
    context[out_var] = text
    return {"text": text, "output_var": out_var}


async def _step_ai_sentiment(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    text_in = _render(str(cfg.get("input", cfg.get("text", ""))), context).strip()
    if not text_in:
        raise ValueError("ai_sentiment step requires 'input' text.")
    system = (
        "Classify the sentiment of the text. Respond ONLY with JSON: "
        '{"sentiment": "positive"|"negative"|"neutral", "score": <-1..1>}.'
    )
    raw = await _chat(session, workflow, cfg, system, text_in)
    parsed = _parse_json(raw) or {}
    sentiment = str(parsed.get("sentiment") or "").lower().strip()
    if sentiment not in ("positive", "negative", "neutral"):
        low = raw.lower()
        sentiment = (
            "positive"
            if "positive" in low
            else "negative"
            if "negative" in low
            else "neutral"
        )
    out_var = str(cfg.get("output_var") or "sentiment")
    context[out_var] = sentiment
    return {
        "text": sentiment,
        "sentiment": sentiment,
        "score": parsed.get("score"),
        "output_var": out_var,
    }


async def _step_ai_translate(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    text_in = _render(str(cfg.get("input", cfg.get("text", ""))), context).strip()
    if not text_in:
        raise ValueError("ai_translate step requires 'input' text.")
    target = (
        _render(str(cfg.get("target_language", "English")), context).strip()
        or "English"
    )
    system = f"Translate the user's text into {target}. Output only the translation."
    text = await _chat(session, workflow, cfg, system, text_in)
    out_var = str(cfg.get("output_var") or "translation")
    context[out_var] = text
    return {"text": text, "target_language": target, "output_var": out_var}


async def _step_kb_query(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    query = _render(str(cfg.get("query", "")), context).strip()
    if not query:
        raise ValueError("kb_query step requires a 'query'.")
    kb_ids_raw = cfg.get("knowledge_base_ids")
    kb_ids: Optional[list[uuid.UUID]] = (
        None if kb_ids_raw is None else [uuid.UUID(str(k)) for k in kb_ids_raw]
    )
    top_k = int(cfg.get("top_k", 5))

    from app.services.project_scope import resolve_project_id

    project_id = await resolve_project_id(
        session, workflow.organization_id, workflow.project_id
    )
    chunks = await rag_service.search_chunks(
        session,
        query,
        workflow.organization_id,
        project_id=project_id,
        knowledge_base_ids=kb_ids,
        top_k=top_k,
    )
    joined = "\n\n".join(c.content for c in chunks)[:_MAX_OUTPUT_CHARS]
    out_var = str(cfg.get("output_var") or "kb_results")
    context[out_var] = joined
    return {
        "output_var": out_var,
        "match_count": len(chunks),
        "context": joined,
        "sources": [{"document": c.document_name, "score": c.score} for c in chunks],
    }


async def _step_agent_run(
    session: AsyncSession,
    workflow: Workflow,
    cfg: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    agent_id_raw = cfg.get("agent_id")
    if not agent_id_raw:
        raise ValueError("agent_run step requires an 'agent_id'.")
    agent_id = uuid.UUID(str(agent_id_raw))
    agent = await session.get(Agent, agent_id)
    if (
        agent is None
        or agent.organization_id != workflow.organization_id
        or agent.deleted_at is not None
    ):
        raise ValueError("Agent not found in this organization.")

    message = _render(str(cfg.get("message", "")), context).strip()
    if not message:
        raise ValueError("agent_run step requires a 'message'.")

    ctx = OrgContext(
        user_id=workflow.created_by or uuid.uuid4(),
        auth_subject="workflow",
        organization_id=workflow.organization_id,
        membership_role="system",
    )
    runtime = AgentRuntime(session, ctx)
    resp = await runtime.generate_reply(
        agent, [ChatMessage(role="user", content=message)]
    )
    text = (resp.content or "")[:_MAX_OUTPUT_CHARS]
    out_var = str(cfg.get("output_var") or "agent_output")
    context[out_var] = text
    return {"text": text, "output_var": out_var, "agent": agent.name}
