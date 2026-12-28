# Email templates

Transactional email is rendered by `backend/app/services/email_service.py`
from the templates in `backend/app/emails/templates/`. Resend is the primary
provider (`RESEND_API_KEY`, sender `RESEND_FROM` on the verified
`oraone.in` domain); SMTP is the fallback. Both transports send a multipart
message: a hand-written plain-text part first, then the HTML part.

## Design

Every email uses the approved Stitch theme — deep teal `#0F5C54`, marigold
`#E8A33D`, canvas `#FAF7F2`, charcoal `#1C2420`, mint `#E3F0EC`, hairline
`#E7E0D4`, 12–16px radius, no gradients — as table-based, inline-styled HTML
in the shared `_base.html` shell:

- responsive below 620px (full-width card, smaller heading and code, block
  call-to-action);
- dark mode via `color-scheme: light dark` and `prefers-color-scheme`
  overrides (plus Outlook `data-ogsc` hooks);
- Outlook desktop fallbacks (MSO table wrapper, VML buttons);
- accessible structure: `lang="en"`, presentation tables, AA-contrast text,
  digit-by-digit `aria-label` on one-time codes, a hidden preheader, and a
  plain-text twin with the same content and links for text-only clients;
- absolute links built from `FRONTEND_URL` (default `https://oraone.in`),
  a footer that says why the recipient got the email, and working
  Open OraOne / Docs / Help / Privacy links.

## Templates and send paths

| Template               | Sent by                                              | Status                                                         |
| ---------------------- | ---------------------------------------------------- | -------------------------------------------------------------- |
| `login_otp`            | `send_login_otp` (passwordless sign-in)              | Live path                                                      |
| `email_change_otp`     | `send_email_change_otp`                              | Live path                                                      |
| `channel_verification` | `send_channel_verification_code` (channel ownership) | Live path                                                      |
| `team_invite`          | `send_team_invite` (team invitations)                | Live path                                                      |
| `lead_alert`           | `notifications.notify_lead_captured`                 | Live path                                                      |
| `contact_alert`        | `notifications.notify_contact_submission`            | Live path                                                      |
| `booking_alert`        | `notifications` booking alerts                       | Live path                                                      |
| `escalation_alert`     | `escalation_service.deliver_due`                     | Live path                                                      |
| `daily_report`         | `analytics_service.daily_report_email`               | Live path                                                      |
| `newsletter_confirm`   | `newsletter` double opt-in                           | Live path                                                      |
| `workflow_message`     | `workflow_senders` email step                        | Live path                                                      |
| `welcome`              | `send_welcome`                                       | Template + wrapper only; no account-creation flow sends it yet |
| `security_alert`       | `send_security_alert`                                | Template + wrapper only; no sign-in/session flow sends it yet  |
| `billing_notice`       | `send_billing_notice`                                | Template + wrapper only; paid billing is off                   |

Billing copy is honest by construction: the defaults state the free-beta
position ("no payment has been taken and nothing is due", "No payment
due"). A future billing flow must pass the real plan, status and detail
from its own records; the template must never imply a payment happened
when it did not. Security alerts likewise default to "Not recorded" for
device/location rather than inventing facts.

## Renderer rules

- Templates use `{{ name }}` placeholders. HTML values are always escaped;
  plain-text values have line breaks collapsed except in free-text fields
  (`message`, `question`, `notes`, `detail`), so visitor text cannot forge
  lines in the text part.
- Every template is registered in `TEMPLATE_SPECS` with its required
  context keys and footer reason. Rendering an unknown template or missing
  a required key raises instead of sending a half-empty email.
- Call-to-action URLs passed to wrappers are validated as absolute
  http(s) URLs (`_safe_url`); anything else falls back to a safe OraOne
  page, so a `javascript:` href can never reach an inbox.
- One-time-code emails derive their Resend idempotency key from recipient
  - code, so a retried request cannot send a duplicate code.
- Delivery failure returns `False` and is logged with a redacted address;
  nothing is ever reported as delivered without provider acceptance.

## Adding a template

1. Add `<name>.html` and its `<name>.txt` twin with identical tokens.
2. Register it in `TEMPLATE_SPECS` (required keys + footer reason).
3. Add a typed wrapper in `email_service.py` if a flow will send it.
4. Extend `backend/tests/test_email_templates.py` (`SAMPLES` and
   `EXPECTED_SNIPPET`); the suite checks registry/file parity, palette,
   dark mode, absolute links, escaping and honest billing copy for every
   template automatically.

## Previewing

Render any template locally without sending:

```bash
cd backend
python - <<'PY'
from app.services import email_service

html = email_service.render(
    "welcome.html",
    "Welcome to OraOne - set up your AI chat assistant",
    {
        "greeting": "Welcome to OraOne, Asha",
        "workspace_line": "Your workspace, Bright Dental, is ready.",
        "cta_url": "https://oraone.in/studio/getting-started",
    },
    preheader="Three steps to your first captured lead.",
)
open("/tmp/welcome-preview.html", "w").write(html)
PY
```

Open the file in a browser at desktop and mobile widths, and in dark mode,
before changing the shell. Real inbox rendering (Gmail, Outlook, Apple
Mail) still needs a send to test inboxes through the configured provider;
that is an operations check, not something the test suite can prove.
