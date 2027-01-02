"""Voice agent webhooks (workstream 3): inbound calls, speech turns and outbound calls.

Twilio requests TwiML from these endpoints. Each answer speaks the agent's reply
and listens again until the caller hangs up or asks for a person. The AI is the
shared omnichannel pipeline (:func:`omnichannel_service.handle_inbound`), so this
module only handles telephony: signature checks, agent routing, speech turns and
TwiML. Call-end status callbacks (``/api/voice/status``) are served by the
calls routes, where an ended inbound call settles its admission reservation
to the actual duration; they are deliberately not served here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    Depends,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.agent_channel import AgentChannel
from app.database.rls import (
    RLSContext,
    RLSContextError,
    scoped_rls_context,
    stamp_org_context,
)
from app.database.session import get_db, session_scope
from app.services import omnichannel_service
from app.services.calls import guardrails
from app.services.channels import adapters as channel_adapters
from app.services.channels.config import get_channels_config
from app.services.voice import streaming, tts, twiml

router = APIRouter(prefix="/api/voice", tags=["voice"])
log = logging.getLogger("app.voice.routes")

VOICE_CHANNEL = "voice"
# Phone-number channels whose binding also routes voice calls to the same agent.
_PHONE_CHANNELS = ("sms", "whatsapp")
MAX_SILENT_RETRIES = 2
_CAMPAIGN_ID = re.compile(r"[^A-Za-z0-9_-]")
_E164 = re.compile(r"^\+[1-9]\d{6,14}$")
# Caller asks for a person. Matched case-insensitively on whole words.
_HUMAN_REQUEST = re.compile(
    r"\b(human|person|operator|representative|agent|supervisor)\b|\btalk to (?:someone|somebody)\b",
    re.IGNORECASE,
)
# Outbound opening: AI identity, transcription disclosure and the opt-out
# route are stated before anything else. Audio recording is off; enabling it
# requires updating this disclosure first.
_OUTBOUND_GREETING = (
    "Hi, this is {name}, an AI assistant calling on behalf of the business. "
    "This conversation may be transcribed and stored. "
    "Is now a good time to talk for a moment? "
    "You can say stop at any time to end calls like this."
)
_FALLBACK_ANSWER = (
    "Sorry, I couldn't come up with an answer to that. Could you rephrase it?"
)


def _xml(body: str) -> Response:
    return Response(content=body, media_type="application/xml")


def _digits(raw: str | None) -> str:
    """Keep digits and a leading plus; drops prefixes such as ``tel:`` or ``whatsapp:``."""
    return re.sub(r"[^\d+]", "", raw or "")


async def _read_form(request: Request) -> dict:
    return dict((await request.form()).items())


def _is_signed(request: Request, form: dict) -> bool:
    """Verify Twilio's signature over the public URL, query string and form fields.

    Fails closed when the auth token or the public base URL is not configured,
    because the signed URL cannot be reconstructed without the base URL.
    """
    cfg = get_channels_config()
    if not cfg.twilio_auth_token or not cfg.public_api_base_url:
        return False
    url = cfg.public_api_base_url + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    return channel_adapters.verify_twilio_signature(
        cfg.twilio_auth_token,
        url,
        form,
        request.headers.get("x-twilio-signature"),
    )


def _calling_blocked_by_config() -> bool:
    """True when the enable switch, kill switch or cap settings block calling.

    Checked on every voice webhook, so turning the kill switch on stops new
    calls and ends in-progress conversations at the next speech turn. The
    caller only hears that the number is unavailable; configuration detail
    stays in operator logs.
    """
    reason = guardrails.config_block_reason()
    if reason is not None:
        log.info("voice_call_blocked reason=config")
        return True
    return False


async def _admit_inbound_call(db: AsyncSession, organization_id, call_sid: str) -> bool:
    """Meter an inbound call against the caps before it is answered.

    Fails closed: a reached cap, the kill switch, or any failure to record
    the metering row (including the commit) refuses the call, so inbound
    minutes are never served uncounted.
    """
    try:
        reason = await guardrails.admit_inbound_call(
            db, organization_id=organization_id, call_sid=call_sid
        )
        if reason is not None:
            await db.rollback()
            return False
        await db.commit()
    except Exception:  # noqa: BLE001 - unmetered usage must not be answered
        await db.rollback()
        log.exception("inbound call metering failed; refusing call")
        return False
    return True


async def _inbound_continuation_blocked(
    db: AsyncSession, organization_id, call_sid: str
) -> bool:
    """True when an in-progress inbound call must end at this speech turn.

    Fails closed: an unmetered call, a call past its maximum length, a
    reached cap, or unverifiable usage all end the conversation.
    """
    try:
        reason = await guardrails.inbound_continuation_block_reason(
            db, organization_id=organization_id, call_sid=call_sid
        )
    except Exception:  # noqa: BLE001 - unverifiable usage must not spend
        await db.rollback()
        log.exception("inbound continuation check failed; ending call")
        return True
    return reason is not None


async def _calling_blocked_for_org(
    db: AsyncSession, organization_id, *, reserve: bool
) -> bool:
    """True when the organization's minute/spend caps block this call.

    Fails closed: if usage cannot be verified, the call does not continue.
    """
    try:
        reason = await guardrails.check_org_caps(
            db, organization_id=organization_id, reserve=reserve
        )
    except Exception:  # noqa: BLE001 - unverifiable usage must not spend
        await db.rollback()
        log.exception("voice cap check failed; blocking call")
        return True
    return reason is not None


def _voice() -> str:
    return get_channels_config().voice_say_voice or twiml.DEFAULT_VOICE


async def _speak(text: str) -> str:
    """Speech verb for one spoken turn: ElevenLabs when configured, else Twilio's ``<Say>``."""
    return await tts.render_speech(text, voice=_voice(), cfg=get_channels_config())


def _handoff_number() -> Optional[str]:
    raw = (get_channels_config().voice_handoff_number or "").strip()
    return raw if _E164.match(raw) else None


def _action_url(direction: str, retry: int) -> str:
    """Absolute gather action so Twilio posts back to a URL we can verify."""
    base = get_channels_config().public_api_base_url + "/api/voice/gather"
    params: dict[str, str | int] = {"retry": retry}
    if direction == "outbound":
        params["direction"] = "outbound"
    return f"{base}?{urlencode(params)}"


def _speech_timeout() -> str:
    """Gather endpointing: configured whole seconds, else Twilio's ``auto``."""
    raw = str(getattr(get_channels_config(), "voice_gather_speech_timeout", "auto"))
    if raw == "auto":
        return raw
    try:
        seconds = int(raw)
    except ValueError:
        return "auto"
    return str(seconds) if 1 <= seconds <= 10 else "auto"


def _relay_action_url(direction: str) -> str:
    base = get_channels_config().public_api_base_url + "/api/voice/relay-ended"
    return f"{base}?{urlencode({'direction': direction})}"


def _streaming_twiml(
    binding, form: dict, direction: str, greeting_text: str
) -> Optional[str]:
    """ConversationRelay TwiML for this admitted call, or None to use Gather.

    Streaming is offered only when the feature flag is on and every setting
    validates (see :func:`streaming.streaming_ready`); any doubt keeps the
    proven Gather flow for this call.
    """
    cfg = get_channels_config()
    ready, reason = streaming.streaming_ready(cfg)
    if not ready:
        if getattr(cfg, "voice_streaming_enabled", False):
            log.warning("voice streaming enabled but not ready: %s", reason)
        return None
    business_number, contact_number = _call_parties(form, direction)
    try:
        token = streaming.mint_session_token(
            {
                "org_id": str(binding.organization_id),
                "agent_id": str(binding.agent_id),
                "project_id": str(binding.project_id) if binding.project_id else None,
                "direction": direction,
                "call_sid": str(form.get("CallSid") or ""),
                "business": business_number,
                "contact": contact_number,
            },
            key=cfg.twilio_auth_token,
        )
    except Exception:  # noqa: BLE001 - fall back rather than fail the call
        log.exception("voice streaming session token failed; using Gather")
        return None
    return twiml.conversation_relay(
        websocket_url=streaming.relay_websocket_url(cfg),
        action=_relay_action_url(direction),
        welcome_greeting=greeting_text,
        session_token=token,
        voice_id=cfg.elevenlabs_voice_id,
        language=cfg.voice_streaming_language,
        transcription_provider=cfg.voice_streaming_transcription_provider,
        speech_model=cfg.voice_streaming_speech_model,
        # End-of-turn threshold is a Deepgram Flux setting; sending it to
        # another transcription provider can fail the session.
        eot_threshold=(
            str(cfg.voice_streaming_eot_threshold)
            if cfg.voice_streaming_transcription_provider == "Deepgram"
            else ""
        ),
        interrupt_sensitivity=cfg.voice_streaming_interrupt_sensitivity,
    )


def _call_parties(form: dict, direction: str) -> tuple[str, str]:
    """Return ``(business_number, contact_number)`` for a call in either direction."""
    if direction == "outbound":
        # We placed the call: From is our number, To is the person we called.
        return _digits(form.get("From")), _digits(form.get("To"))
    return _digits(form.get("To")), _digits(form.get("From"))


async def _resolve_binding_inner(
    db: AsyncSession, business_number: str
) -> Optional[AgentChannel]:
    """Find the agent that owns this business number.

    Prefers an explicit ``voice`` binding. Falls back to an enabled SMS or WhatsApp
    binding on the same number so one business line can serve both.
    """
    if not business_number:
        return None
    bare = business_number.lstrip("+")
    variants = [bare, f"+{bare}"]
    base = (
        select(AgentChannel)
        .where(AgentChannel.phone_number.in_(variants))
        .where(AgentChannel.enabled.is_(True))
        # Claiming a number never routes calls: ownership must be verified.
        .where(AgentChannel.identifier_verified.is_(True))
    )
    binding = await db.scalar(base.where(AgentChannel.channel == VOICE_CHANNEL))
    if binding is None:
        binding = await db.scalar(base.where(AgentChannel.channel.in_(_PHONE_CHANNELS)))
    return binding


async def _resolve_binding(db: AsyncSession, business_number: str):
    """Resolve the binding in scoped service context, then pin its tenant.

    The number lookup is cross-tenant by nature; once a binding is found
    the session is stamped with that organization so the rest of the call
    is tenant-scoped. No binding leaves no context. Stamp failure raises
    RLSContextError; callers answer 503, never unstamped.
    """
    async with scoped_rls_context(
        db, RLSContext(service_bypass=True), reason="voice_binding_resolution"
    ):
        binding = await _resolve_binding_inner(db, business_number)
    if binding is not None:
        await stamp_org_context(db, organization_id=binding.organization_id)
    return binding


async def _agent_name(db: AsyncSession, agent_id) -> str:
    name = await db.scalar(select(Agent.name).where(Agent.id == agent_id))
    return (name or "our assistant")[:80]


def _retry_count(raw: str | None) -> int:
    try:
        value = int(raw or 0)
    except ValueError:
        return MAX_SILENT_RETRIES  # malformed counter: end the call rather than loop
    return max(0, min(value, MAX_SILENT_RETRIES))


@router.post("/inbound")
async def inbound_call(request: Request, db: AsyncSession = Depends(get_db)):
    """Twilio voice webhook for a call to the business number: greet and listen."""
    form = await _read_form(request)
    if not _is_signed(request, form):
        return Response(status_code=401)
    if _calling_blocked_by_config():
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    try:
        binding = await _resolve_binding(db, _call_parties(form, "inbound")[0])
    except RLSContextError:
        return Response(status_code=503)
    if binding is None:
        log.info("inbound voice call to an unbound number")
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    # Meter before answering: admission reserves the maximum call length
    # against the organization's minute and spend caps, idempotently by
    # provider call id, and refuses the call when either cap is reached.
    if not await _admit_inbound_call(
        db, binding.organization_id, str(form.get("CallSid") or "")
    ):
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    relay = _streaming_twiml(binding, form, "inbound", twiml.GREETING_TEXT)
    if relay is not None:
        return _xml(relay)
    verb = await _speak(twiml.GREETING_TEXT)
    return _xml(
        twiml.greeting(
            action=_action_url("inbound", 0),
            voice=_voice(),
            verb=verb,
            speech_timeout=_speech_timeout(),
        )
    )


@router.post("/gather")
async def gather_speech(request: Request, db: AsyncSession = Depends(get_db)):
    """Receive one caller turn (``SpeechResult``), answer it and listen again."""
    form = await _read_form(request)
    if not _is_signed(request, form):
        return Response(status_code=401)
    if _calling_blocked_by_config():
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))

    direction = (
        "outbound" if request.query_params.get("direction") == "outbound" else "inbound"
    )
    retry = _retry_count(request.query_params.get("retry"))
    business_number, contact_number = _call_parties(form, direction)
    try:
        binding = await _resolve_binding(db, business_number)
    except RLSContextError:
        return Response(status_code=503)
    if binding is None:
        log.info("voice turn for an unbound number (%s)", direction)
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    # Continuing-call check: no new reservation (the call already reserved
    # its maximum at admission or dial time), but a reached cap or the kill
    # switch ends the conversation at this turn instead of spending further.
    # An inbound turn must also belong to a metered call still inside its
    # maximum length; anything else is refused rather than served uncounted.
    if direction == "inbound":
        blocked = await _inbound_continuation_blocked(
            db, binding.organization_id, str(form.get("CallSid") or "")
        )
    else:
        blocked = await _calling_blocked_for_org(
            db, binding.organization_id, reserve=False
        )
    if blocked:
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))

    speech = (form.get("SpeechResult") or "").strip()
    if not speech:
        if retry >= MAX_SILENT_RETRIES:
            return _xml(twiml.goodbye(twiml.SILENT_GOODBYE_TEXT, voice=_voice()))
        verb = await _speak(twiml.RETRY_TEXT)
        return _xml(
            twiml.reprompt(
                action=_action_url(direction, retry + 1),
                voice=_voice(),
                verb=verb,
                speech_timeout=_speech_timeout(),
            )
        )

    if _HUMAN_REQUEST.search(speech):
        number = _handoff_number()
        log.info(
            "voice handoff requested (team line %s)", "set" if number else "not set"
        )
        return _xml(twiml.handoff(voice=_voice(), team_number=number))

    msg = omnichannel_service.InboundMessage(
        channel=VOICE_CHANNEL,
        organization_id=binding.organization_id,
        agent_id=binding.agent_id,
        project_id=binding.project_id,
        text=speech,
        phone=contact_number or None,
        external_id=contact_number or None,
        external_thread_id=form.get("CallSid") or None,
        meta={"direction": direction},
    )
    try:
        reply = await omnichannel_service.handle_inbound(db, msg)
    except Exception:  # noqa: BLE001
        await db.rollback()
        log.exception("voice turn failed")
        return _xml(twiml.goodbye(twiml.ERROR_TEXT, voice=_voice()))
    try:
        await db.commit()
    except Exception:  # noqa: BLE001
        await db.rollback()
        log.exception("voice turn persistence failed")
        return Response(status_code=503)

    if reply.opted_out:
        # The caller asked not to be contacted: close the call without an AI answer.
        return _xml(twiml.goodbye(twiml.OPT_OUT_TEXT, voice=_voice()))

    answer = twiml.clip_answer(reply.text) if reply.handled else ""
    spoken = answer or _FALLBACK_ANSWER
    verb = await _speak(spoken)
    return _xml(
        twiml.reply(
            spoken,
            action=_action_url(direction, 0),
            voice=_voice(),
            verb=verb,
            speech_timeout=_speech_timeout(),
        )
    )


@router.get("/audio/{key}.mp3")
async def voice_audio(key: str):
    """Serve MP3 produced by this server for a voice reply, for Twilio's ``<Play>``.

    Public by design: Twilio fetches it without a signature. The key is an HMAC of the
    spoken text, keyed with a server secret, and only audio this process synthesised is
    cached, so unknown or expired keys return 404.
    """
    audio = tts.get_audio(key)
    if audio is None:
        return Response(status_code=404)
    return Response(
        content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"}
    )


@router.post("/twiml")
async def outbound_twiml(request: Request, db: AsyncSession = Depends(get_db)):
    """TwiML for an outbound call placed by the campaign queue, fetched when the callee answers.

    The ``attempt`` query parameter is logged for traceability only. It is signed
    with the URL but never used to authorize anything: the agent is resolved from
    the business number on the call.
    """
    form = await _read_form(request)
    if not _is_signed(request, form):
        return Response(status_code=401)
    if _calling_blocked_by_config():
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))

    attempt = _CAMPAIGN_ID.sub("", request.query_params.get("attempt") or "")[:64]
    log.info("outbound voice call answered (attempt=%s)", attempt or "none")

    business_number, _ = _call_parties(form, "outbound")
    try:
        binding = await _resolve_binding(db, business_number)
    except RLSContextError:
        return Response(status_code=503)
    if binding is None:
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    if await _calling_blocked_for_org(db, binding.organization_id, reserve=False):
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))

    name = await _agent_name(db, binding.agent_id)
    greeting_text = _OUTBOUND_GREETING.format(name=name)
    relay = _streaming_twiml(binding, form, "outbound", greeting_text)
    if relay is not None:
        return _xml(relay)
    verb = await _speak(greeting_text)
    return _xml(
        twiml.greeting(
            greeting_text,
            action=_action_url("outbound", 0),
            voice=_voice(),
            verb=verb,
            speech_timeout=_speech_timeout(),
        )
    )


# ── Streaming voice (ConversationRelay) ──────────────────────────────────────
# The webhook above admits and meters the call exactly as for Gather, then
# hands it to a WebSocket. Twilio transcribes with end-of-turn detection and
# speaks the sentence tokens streamed back; caller speech during a reply
# arrives as an interrupt and cancels the turn (barge-in). When the session
# ends, Twilio posts to /relay-ended, which is where handoff, opt-out and
# Gather fallback are decided. The Gather endpoints remain the fallback for
# every failure and for when the feature flag is off.


@router.post("/relay-ended")
async def relay_ended(request: Request, db: AsyncSession = Depends(get_db)):
    """TwiML after a ConversationRelay session ends, for any reason.

    A provider/session failure or an explicit fallback request continues the
    same call on the Gather flow; handoff and opt-out close it as the Gather
    flow would; a normal end (caller hung up) hangs up without speaking.
    """
    form = await _read_form(request)
    if not _is_signed(request, form):
        return Response(status_code=401)
    if _calling_blocked_by_config():
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    direction = (
        "outbound" if request.query_params.get("direction") == "outbound" else "inbound"
    )
    reason = ""
    raw_handoff = form.get("HandoffData") or ""
    if raw_handoff:
        try:
            parsed = json.loads(raw_handoff)
            if isinstance(parsed, dict):
                reason = str(parsed.get("reason") or "")
        except (TypeError, ValueError):
            reason = ""
    if reason == "handoff":
        return _xml(twiml.handoff(voice=_voice(), team_number=_handoff_number()))
    if reason == "opt_out":
        return _xml(twiml.goodbye(twiml.OPT_OUT_TEXT, voice=_voice()))
    failed = (
        reason == "fallback"
        or bool(form.get("ErrorCode"))
        or str(form.get("SessionStatus") or "").lower() == "failed"
    )
    if not failed:
        return _xml(twiml.hangup())
    log.info(
        "voice streaming session ended with failure; falling back to Gather "
        "(direction=%s error=%s)",
        direction,
        form.get("ErrorCode") or "none",
    )
    business_number, _ = _call_parties(form, direction)
    try:
        binding = await _resolve_binding(db, business_number)
    except RLSContextError:
        return Response(status_code=503)
    if binding is None:
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    if direction == "inbound":
        blocked = await _inbound_continuation_blocked(
            db, binding.organization_id, str(form.get("CallSid") or "")
        )
    else:
        blocked = await _calling_blocked_for_org(
            db, binding.organization_id, reserve=False
        )
    if blocked:
        return _xml(twiml.goodbye(twiml.UNAVAILABLE_TEXT, voice=_voice()))
    verb = await _speak(twiml.FALLBACK_CONTINUE_TEXT)
    return _xml(
        twiml.greeting(
            twiml.FALLBACK_CONTINUE_TEXT,
            action=_action_url(direction, 0),
            voice=_voice(),
            verb=verb,
            speech_timeout=_speech_timeout(),
        )
    )


@dataclass
class _RelayState:
    """Per-call streaming session state, bound by the signed session token."""

    payload: dict[str, Any]
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    turn_task: Optional[asyncio.Task] = None
    ended: bool = False

    @property
    def direction(self) -> str:
        return "outbound" if self.payload.get("direction") == "outbound" else "inbound"


async def _relay_send(websocket: WebSocket, state: _RelayState, message: dict) -> None:
    async with state.send_lock:
        await websocket.send_json(message)


async def _relay_end(websocket: WebSocket, state: _RelayState, reason: str) -> None:
    if state.ended:
        return
    state.ended = True
    await _relay_send(
        websocket,
        state,
        {"type": "end", "handoffData": json.dumps({"reason": reason})},
    )


def _record_partial_background(
    organization_id: uuid.UUID, conversation_id: uuid.UUID, spoken: str
) -> None:
    """Persist a barged-in partial reply from a fresh task and session.

    The turn task is being cancelled, so this cannot be awaited inline; a
    separate task with its own session survives the cancellation. Failure
    only loses the partial history line, never the call.
    """

    async def _record() -> None:
        try:
            async with session_scope() as db:
                await stamp_org_context(db, organization_id=organization_id)
                await omnichannel_service.record_partial_reply(
                    db, conversation_id=conversation_id, text=spoken
                )
        except Exception:  # noqa: BLE001
            log.exception("partial voice reply could not be recorded")

    asyncio.get_running_loop().create_task(_record())


async def _run_relay_turn(
    websocket: WebSocket,
    state: _RelayState,
    speech: str,
    latency: streaming.TurnLatency,
) -> None:
    payload = state.payload
    spoken: list[str] = []
    conversation_id: Optional[uuid.UUID] = None
    try:
        if _calling_blocked_by_config():
            latency.outcome = "blocked"
            await _relay_send(
                websocket,
                state,
                {"type": "text", "token": twiml.UNAVAILABLE_TEXT, "last": True},
            )
            await _relay_end(websocket, state, "complete")
            return
        if _HUMAN_REQUEST.search(speech):
            latency.outcome = "handoff"
            await _relay_end(websocket, state, "handoff")
            return
        organization_id = uuid.UUID(str(payload["org_id"]))
        agent_id = uuid.UUID(str(payload["agent_id"]))
        project_id = (
            uuid.UUID(str(payload["project_id"])) if payload.get("project_id") else None
        )
        async with session_scope() as db:
            await stamp_org_context(db, organization_id=organization_id)
            if state.direction == "inbound":
                blocked = await _inbound_continuation_blocked(
                    db, organization_id, str(payload.get("call_sid") or "")
                )
            else:
                blocked = await _calling_blocked_for_org(
                    db, organization_id, reserve=False
                )
            if blocked:
                latency.outcome = "blocked"
                await _relay_send(
                    websocket,
                    state,
                    {"type": "text", "token": twiml.UNAVAILABLE_TEXT, "last": True},
                )
                await _relay_end(websocket, state, "complete")
                return
            msg = omnichannel_service.InboundMessage(
                channel=VOICE_CHANNEL,
                organization_id=organization_id,
                agent_id=agent_id,
                project_id=project_id,
                text=speech,
                phone=payload.get("contact") or None,
                external_id=payload.get("contact") or None,
                external_thread_id=payload.get("call_sid") or None,
                meta={"direction": state.direction, "transport": "conversation_relay"},
            )
            async for event in omnichannel_service.handle_inbound_stream(
                db,
                msg,
                on_first_token=latency.mark_llm_first_token,
                latency=latency,
            ):
                if event.conversation_id is not None:
                    conversation_id = event.conversation_id
                if event.kind == "sentence" and event.text:
                    latency.mark_first_sentence()
                    await _relay_send(
                        websocket,
                        state,
                        {"type": "text", "token": event.text + " ", "last": False},
                    )
                    latency.mark_first_audio()
                    spoken.append(event.text)
                elif event.kind == "final" and event.reply is not None:
                    if event.reply.opted_out:
                        latency.outcome = "opt_out"
                        await _relay_end(websocket, state, "opt_out")
                        return
                    if not spoken:
                        fallback = _FALLBACK_ANSWER
                        latency.mark_first_sentence()
                        await _relay_send(
                            websocket,
                            state,
                            {"type": "text", "token": fallback, "last": False},
                        )
                        latency.mark_first_audio()
                        spoken.append(fallback)
        await _relay_send(websocket, state, {"type": "text", "token": "", "last": True})
    except asyncio.CancelledError:
        # Barge-in: stop generating/speaking now; keep what was heard.
        latency.interrupted = True
        latency.outcome = "interrupted"
        if spoken and conversation_id is not None:
            try:
                _record_partial_background(
                    uuid.UUID(str(payload["org_id"])),
                    conversation_id,
                    " ".join(spoken),
                )
            except Exception:  # noqa: BLE001
                log.exception("partial voice reply recording could not start")
        raise
    except Exception:  # noqa: BLE001 - the call continues on Gather
        latency.outcome = "error"
        log.exception("voice streaming turn failed; falling back to Gather")
        try:
            await _relay_end(websocket, state, "fallback")
        except Exception:  # noqa: BLE001
            log.exception("voice streaming fallback signal could not be sent")
    finally:
        latency.log()


@router.websocket("/relay")
async def relay_socket(websocket: WebSocket):
    """ConversationRelay WebSocket: setup, prompt, interrupt, dtmf, error.

    Fail-closed twice: the handshake must carry Twilio's signature over the
    exact ``wss://`` URL from the TwiML, and the setup message must carry
    the signed session token minted when the call was admitted, matching
    this call's id and parties. Anything else is refused before a turn runs.
    """
    cfg = get_channels_config()
    ready, _reason = streaming.streaming_ready(cfg)
    if not ready:
        await websocket.close(code=4403)
        return
    signed = channel_adapters.verify_twilio_signature(
        cfg.twilio_auth_token,
        streaming.relay_websocket_url(cfg),
        {},
        websocket.headers.get("x-twilio-signature"),
    )
    if not signed:
        log.warning("voice streaming socket refused: bad handshake signature")
        await websocket.close(code=4401)
        return
    await websocket.accept()
    state: Optional[_RelayState] = None
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(message, dict):
                continue
            kind = message.get("type")
            if kind == "setup":
                params = message.get("customParameters") or {}
                payload = streaming.verify_session_token(
                    params.get("sessionToken") if isinstance(params, dict) else None,
                    key=cfg.twilio_auth_token,
                )
                call_sid = str(message.get("callSid") or "")
                parties_match = payload is not None and {
                    _digits(message.get("from")),
                    _digits(message.get("to")),
                } == {
                    str(payload.get("business") or ""),
                    str(payload.get("contact") or ""),
                }
                if (
                    payload is None
                    or not call_sid
                    or call_sid != str(payload.get("call_sid") or "")
                    or not parties_match
                ):
                    log.warning("voice streaming socket refused: bad session token")
                    await websocket.close(code=4401)
                    return
                state = _RelayState(payload=payload)
            elif kind == "prompt":
                if state is None or state.ended:
                    continue
                if message.get("last") is False:
                    continue  # partial transcript; wait for the finished turn
                speech = str(message.get("voicePrompt") or "").strip()
                if not speech:
                    continue
                if state.turn_task is not None and not state.turn_task.done():
                    state.turn_task.cancel()
                latency = streaming.TurnLatency(
                    transport="conversation_relay",
                    call_sid=str(state.payload.get("call_sid") or ""),
                )
                latency.mark_stt_end()
                state.turn_task = asyncio.create_task(
                    _run_relay_turn(websocket, state, speech, latency)
                )
            elif kind == "interrupt":
                if state is not None and state.turn_task is not None:
                    if not state.turn_task.done():
                        state.turn_task.cancel()
            elif kind == "dtmf":
                log.info("voice streaming dtmf received")
            elif kind == "error":
                # Mid-call provider failure (often TTS): the call stays up
                # but the voice may be gone, so continue on Gather.
                log.warning(
                    "voice streaming provider error: %s",
                    str(message.get("description") or "")[:200],
                )
                if state is not None:
                    if state.turn_task is not None and not state.turn_task.done():
                        state.turn_task.cancel()
                    await _relay_end(websocket, state, "fallback")
            # Unknown message types are ignored; Twilio ends the session
            # itself after repeated unidentified messages from our side.
    except WebSocketDisconnect:
        pass
    finally:
        if state is not None and state.turn_task is not None:
            if not state.turn_task.done():
                state.turn_task.cancel()
