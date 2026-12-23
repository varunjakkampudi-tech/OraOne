# Admin and system states — wording audit

Scope: admin routes and components, system-state components (loading, error,
access, empty, feedback, 404, offline, maintenance), and their visual tests.
Checked against the Stitch admin and system-state boards (route-map seq
56–65, deep teal `#0F5C54` with marigold accents).

## Defects from the design boards, fixed in implementation

- The errors board shows `support@oraone.in`. That mailbox is not confirmed
  anywhere in this repository. The only confirmed, monitored mailbox is
  `founder@oraone.in` (see `SUPPORT.md` and `src/components/site/layout.ts`),
  so every state surface shows that address and no other.
- The maintenance board shows an invented return time ("Today, 2:30 PM IST").
  No return time is shown. The maintenance state says the team will be back
  as soon as the work is done and offers a real "Check status" reload. A time
  may only be added when operations has confirmed one.
- The server-error board claims the team has been notified and that a named
  customer's chat keeps working. Neither is known at render time, so the
  error state only says the page could not load, the data is safe, and how to
  retry or reach support.
- The admin system board shows operator alerts going to the same unconfirmed
  mailbox; it is not used anywhere in the admin console.
- Sample names, workspaces and counts on the boards are layout samples. They
  are never presented as real customers, metrics or testimonials; verified
  admin pages load live data, and pages without an endpoint say so plainly.
- No phone number, price, plan amount or rating appears in admin or state
  surfaces. Billing stays described as off during early access, with no
  amounts, matching the billing board's "no amounts" note.
- WhatsApp, voice calls and Telugu stay labelled "Coming soon" wherever the
  admin console mentions channel status; website chat is the live channel.

## Production wording

- No owner name appears in any admin or state surface.
- No wording about how the product was designed or reviewed appears in the
  UI. The one exception is functional and development-only: the admin design
  preview banner and its "Open design preview" link exist only in
  development builds (`import.meta.env.DEV`); production builds clear the
  preview flag and always verify the signed-in account, so preview wording
  can never reach a production visitor. The banner is kept because sample
  data must stay labelled as sample while it is on screen.
- "Demo" appears only as a real submission type in the support inbox
  (contact, demo and sales requests from the public site), never as a label
  for the product itself.
- Every control does something real: retry reloads or re-runs loaders,
  offline retry checks the connection first and says so if still offline,
  dismiss closes the banner, and navigation links go to real routes. The
  previously disabled "Manage unavailable" button was replaced with a working
  "System health" link.

## States covered

Loading (splash, route loader, skeleton cards, button saving state, navigation
progress), error (404, server error, rate limit, offline banner and page,
maintenance), access (sign-in required, restricted role, verification
failure), empty (no records, not-connected panels), feedback (success, error
and info banners, field errors, confirmation dialog with server-confirmed
success only).
