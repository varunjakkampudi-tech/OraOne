# AI calling pilot runbook

Voice calling is **Coming soon** in the product. This runbook covers the
controlled pilot only: the owner's own number and consenting testers, in
English, with no customer campaigns. Public wording stays "Coming soon"
until live testing passes and the launch checks at the end of this document
are complete.

Calling is fail-closed. It stays off until every guardrail setting below is
deliberately configured on the server, and it stops again the moment the
kill switch is turned on. No setting in this document is changed from the
admin console; guardrails live only in the deployment environment
(`backend/.env.production` on the server).

## Guardrail settings

| Setting                                       | Pilot value | Meaning                                                                                                                                                 |
| --------------------------------------------- | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `VOICE_CALLING_ENABLED`                       | `true`      | Master switch. Anything other than exactly `true` keeps calling off.                                                                                    |
| `VOICE_CALLING_KILL_SWITCH`                   | unset       | Emergency stop. When `true`, no call is placed or continued, whatever the other settings say.                                                           |
| `VOICE_CALLING_ORG_MINUTE_CAP`                | `100`       | Hard cap on billed calling minutes per organization in the cap window. No default; calling cannot be enabled without it.                                |
| `VOICE_CALLING_ORG_SPEND_CAP_INR`             | `1500`      | Hard cap on estimated calling spend per organization in the cap window, in rupees. No default.                                                          |
| `VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR` | `15`        | Estimated all-in cost of one billed minute in rupees. Set at or above the provider's real per-minute cost so the spend cap binds before real spend can. |
| `VOICE_CALLING_MAX_CALL_SECONDS`              | `300`       | Maximum length of one call. Enforced at the provider as the call time limit and reserved against both caps before dialing.                              |
| `VOICE_CALLING_CAP_WINDOW_DAYS`               | `30`        | Rolling window over which the minute and spend caps apply.                                                                                              |

How the caps bind:

- Before a call is placed, recorded usage in the window plus a reservation
  for one maximum-length call must fit inside **both** caps. A finished
  attempt counts its duration rounded up to whole billed minutes; an
  attempt still in progress, and a completed attempt with no recorded
  duration, count a full maximum-length reservation. Unknown usage is
  counted at the maximum, never optimistically.
- Dialing is serialized per organization while the cap check and the claim
  commit, so two campaigns cannot spend the same remaining minutes.
- When a cap blocks dialing, the campaign is paused rather than retried.
  An operator reviews usage first, then restarts it deliberately.
- Every voice webhook re-checks the switches, and each speech turn
  re-checks the caps. Turning the kill switch on therefore ends an
  in-progress conversation at its next turn, and a reached cap stops the
  conversation instead of spending further.
- Invalid values (zero, negative, non-numeric, out of range) block calling.
  They never fall back to a permissive default.
- Inbound calls are metered against the same caps. Before an inbound call
  is answered, admission records a durable metering row (migration
  `0089_inbound_call_usage`) reserving one maximum-length call, keyed by the
  provider call id so a retried webhook cannot count the same call twice.
  The reservation counts in full for the whole cap window, because the real
  inbound duration is not reported back. Admission is serialized per
  organization with outbound dialing, and any failure to verify usage or
  record the metering row refuses the call with the unavailable message
  instead of answering it uncounted. A speech turn for a call with no
  metering record is refused, and a turn past the maximum call length ends
  the call.

The provider balance is a second, structural cap: auto-recharge stays off,
so usage cannot continue past the prepaid balance.

## Provider credentials (Twilio)

Calling needs both Twilio credential uses, and they are not
interchangeable:

| Setting                                        | Needed for                                                                                                                                  |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `TWILIO_ACCOUNT_SID`                           | Every REST URL (placing and fetching calls), including when an API key authenticates the request.                                           |
| `TWILIO_API_KEY_SID` + `TWILIO_API_KEY_SECRET` | Optional pair (both or neither), preferred as the REST basic-auth credential when set.                                                      |
| `TWILIO_AUTH_TOKEN`                            | Verifying `X-Twilio-Signature` on inbound voice webhooks and the call status callback, and the REST credential when no API key pair is set. |
| `TWILIO_PHONE_NUMBER`                          | The calling number, in E.164 form.                                                                                                          |
| `PUBLIC_API_BASE_URL`                          | The exact public `https://` origin Twilio calls; signatures are checked against URLs built from it.                                         |

Inbound and status webhooks still need a valid `TWILIO_AUTH_TOKEN` for
signature validation even when an API key pair is configured: Twilio
computes `X-Twilio-Signature` with the account auth token, and an API
key secret cannot validate it. Without the auth token every webhook is
refused (fail closed) and no call settles, so production startup refuses
a Twilio configuration that sets any `TWILIO_*` value without it, and
calling refuses to start naming it as missing.

## Kill switch procedure

To stop all calling immediately:

1. Pause any running campaign in the product. This stops the queue from
   placing the next call while the server change is applied.
2. Set `VOICE_CALLING_KILL_SWITCH=true` in `backend/.env.production` on the
   server and recreate the backend and worker containers so the new
   environment is read (`docker compose ... up -d backend workers`; a plain
   restart keeps the old environment — see [Runbook](RUNBOOK.md)).
3. Verify: starting a campaign returns "Calling is off", and a test call to
   the voice number hears that the number is unavailable.

To resume, remove the kill switch (or set it to anything other than `true`),
recreate the containers again, and restart campaigns deliberately. Review
the reason for the stop and the usage report before resuming.

Full disable (end of pilot or incident): kill switch on, campaigns paused,
voice binding disabled, provider voice webhook removed, then the voice
provider settings removed from the server environment. Keep the prepaid
balance small; number rental continues while the number is held.

## Consent and disclosure

Outbound calls already require recorded consent before dialing: the
outreach policy blocks contacts without consent, on the do-not-contact
list, or who have opted out; quiet hours (08:00–21:00 contact-local) and a
per-contact daily attempt cap apply; and every check is repeated at dial
time, not only when the campaign is planned.

Opening script (spoken exactly as built; do not shorten it):

- Outbound: "Hi, this is {agent name}, an AI assistant calling on behalf of
  the business. This conversation may be transcribed and stored. Is now a
  good time to talk for a moment? You can say stop at any time to end calls
  like this."
- Inbound: "Hello, thanks for calling. You are speaking with an AI
  assistant, and this conversation may be transcribed and stored. How can I
  help you today?"

Rules that go with the script:

- The AI identity is disclosed in the first sentence of every call. The
  assistant never presents itself as a person.
- Audio recording is off, and the provider request states that explicitly.
  Only the transcript is stored. If recording is ever enabled, the opening
  script must disclose recording before anything is recorded, and consent,
  retention and access rules must be written down first.
- Saying "stop" (or an equivalent opt-out) records the opt-out, ends the
  call politely, and blocks future outreach to that contact.
- Asking for a person transfers to the configured team number when one is
  set, and otherwise ends the call with a written-channel alternative.

## India compliance checklist (DLT / TRAI)

General information for planning, not legal advice. The pilot scope —
owner's own number and consenting testers only — is what keeps the pilot
inside these rules. No customer campaign runs until every item below is
checked for the actual sender, number series and call type.

- [ ] Sender registration: the business sending the calls is registered on
      the DLT platform of its access provider, with the correct entity type
      and documents.
- [ ] Number series matches call type: promotional calls use the 140
      series; service/transactional calls use the 1600/1601 series. A
      non-Indian caller ID does not satisfy this for customer campaigns.
- [ ] Automated/A2P calling is declared to the operator as required, and
      the voice provider route supports that declaration.
- [ ] Consent: every called contact has recorded, provable consent for
      this call type, captured before the campaign, with source and date.
- [ ] DND: numbers are scrubbed against the national do-not-disturb
      registry and the organization's own do-not-contact list before
      dialing, and opt-outs are honoured immediately.
- [ ] Calling hours: calls only inside permitted hours in the contact's
      local time (the product enforces 08:00–21:00).
- [ ] Caller ID is a real, reachable number that identifies the business;
      no spoofed or rotating numbers.
- [ ] Disclosure: AI identity, transcription/storage, and the opt-out
      route are stated at the start of every call (script above).
- [ ] Records: consent proof, attempt outcomes, durations and opt-outs are
      retained and exportable for complaint handling.
- [ ] Provider terms: the telephony and speech providers' acceptable-use
      and India-calling terms are checked for the exact traffic type, and
      geo-permissions are limited to the countries actually called.
- [ ] Legal review of the final call script, consent wording and privacy
      notice is complete before customer traffic.

## Payment conditions

- Total pilot spend cap: **Rs 1,500**, drawn from the existing prepaid
  provider balance first. Expected new payment: **Rs 0**.
- Auto-recharge stays **off** at the provider. No subscription is started
  for the pilot.
- A top-up is allowed only when the checked balance is below **US $8**, and
  then exactly **US $10** in one step (estimated card debit Rs 1,095–1,130
  including tax and bank charges), still inside the Rs 1,500 cap. The
  provider bills in US dollars only, so this top-up needs the owner's
  explicit waiver of the rupee-only payment rule for that one payment.
- Every payment or subscription needs both recorded approvals before money
  moves. If either approval is a hold or a no, nothing is paid and the
  pilot waits.
- The owner makes any payment personally. Card details are never entered
  by anyone else, and no payment is made from a link in a message — only
  from the provider console reached directly.
- If the balance is zero, negative, or the account is suspended, stop and
  report. Do not improvise a larger top-up.

## Streaming voice transport (optional, off by default)

The standard flow waits for a finished transcript, a finished model answer
and a finished speech file before the caller hears anything. The streaming
transport removes those waits: the provider transcribes with end-of-turn
detection, the answer is generated as a stream, each completed sentence is
sent for speech synthesis immediately, and caller speech during a reply
interrupts it (barge-in). The opening disclosure, consent, caps, metering,
handoff and opt-out behaviour are identical; only the transport changes.

It stays off unless `VOICE_STREAMING_ENABLED=true` is set in the deployment
environment **and** the public base URL is https, the provider auth token is
set, and an ElevenLabs voice id is configured. Any missing or invalid
setting keeps calls on the standard flow. A session failure mid-call also
continues the same call on the standard flow instead of dropping it.

Before enabling it on a live number, verify each of these with a test call
to the owner's own number — none of them can be proven without one:

- [ ] The provider account has the streaming voice feature enabled
      (ConversationRelay onboarding in the provider console).
- [ ] The configured ElevenLabs voice id is available to the provider's
      managed ElevenLabs speech; a voice from a separate ElevenLabs account
      may not be, in which case sessions fail over to the standard flow.
- [ ] First-reply latency feels conversational and the per-turn
      `voice_turn_latency` log lines show the measured timings. On this
      transport first-audio time is the moment the first sentence was
      handed to the provider for synthesis (labelled a proxy in the log),
      because the provider owns playback.
- [ ] Barge-in works: speaking over a reply stops it and the next answer
      addresses the interruption.
- [ ] A call longer than two minutes stays connected (worker timeout and
      proxy WebSocket handling), and a forced session failure continues on
      the standard flow.
- [ ] Per-minute cost is rechecked in the provider console and
      `VOICE_CALLING_ESTIMATED_COST_PER_MINUTE_INR` is raised to cover the
      streaming transport's per-minute charge on top of call minutes, so
      the spend cap still binds first. Enabling streaming without this
      step understates spend against the cap.

Optional tuning, all deployment-environment only:
`VOICE_STREAMING_LANGUAGE` (default `en-US`),
`VOICE_STREAMING_TRANSCRIPTION_PROVIDER` (`Deepgram` or `Google`),
`VOICE_STREAMING_SPEECH_MODEL` (default `flux-general-en`),
`VOICE_STREAMING_EOT_THRESHOLD` (default `0.7`; lower answers sooner but
may cut callers off), `VOICE_STREAMING_INTERRUPT_SENSITIVITY` (default
`medium`). `VOICE_GATHER_SPEECH_TIMEOUT` separately shortens endpointing
on the standard flow (`auto`, or whole seconds of silence).

## Metrics report before further spend

No further top-up, subscription, cap increase or scope expansion until a
metrics report is reviewed and approved. The report covers the whole pilot
window and is built from recorded attempts and the provider console:

- calls attempted, answered, completed, failed (by outcome), and skipped
  (by reason);
- billed minutes and estimated spend against both caps, plus the actual
  provider balance movement and any tax charged;
- average and maximum call duration, and how many calls hit the maximum
  length;
- opt-outs, handoff requests, and any complaint or wrong-number report;
- speech quality notes per test call (understanding, reply relevance,
  voice naturalness, latency feel) and every defect found;
- consent and disclosure check: script heard in full on every test call;
- recommendation: stop, continue within the same caps, or propose a new
  cap with reasons. A new cap is a new approval, not an edit.

## Activation order (pilot)

1. Confirm both payment approvals are recorded and the payment conditions
   above are understood.
2. Check the provider console: balance, auto-recharge off, number and its
   capabilities, geo-permissions limited to the pilot destination, speech
   provider credits and voice selection. Pay Rs 0, or the conditional
   US $10 top-up only if the balance rule requires it.
3. Set the provider voice webhook to the public inbound voice endpoint and
   verify the voice binding for the number is enabled and verified.
4. Set the guardrail settings above plus the provider settings in the
   server environment, then recreate the backend and worker containers.
5. Verify fail-closed behaviour first: with the kill switch on, a campaign
   start is refused and an inbound test call hears the unavailable message.
   Then turn the kill switch off and recreate again.
6. Run the live test script with the owner's number and consenting
   testers: inbound greeting and disclosure, question answering, silent
   caller, handoff request, opt-out, outbound consent script, quiet-hours
   skip, cap pause, kill switch mid-conversation. Record minutes and spend
   after each call.
7. Produce the metrics report. Keep public wording at "Coming soon" until
   the report is approved and the launch checklist is complete.
