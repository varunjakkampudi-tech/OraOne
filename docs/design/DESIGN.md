# OraOne interface design system

This document records implementation rules for migrating approved OraOne
screens into the existing application. **The Stitch theme (approved
23 December 2026) superseded the palette and typography below** — and the
Theme v3 and Phase 2 Ink & Amber systems that briefly replaced them — with an
off-white canvas, charcoal text, a single deep-teal brand/action colour
(`#0F5C54`), a sparing marigold accent (`#E8A33D`), hairline borders, and
self-hosted Inter everywhere (tokens in `src/styles.css` and
`src/styles/selected-2026.css`, full table in `docs/stitch-ui-tokens.md`, logo
in `src/components/site/Brand.tsx`). The layout, truthful-status, responsive
and interaction rules below still apply; the older colour roles do not.
Keep the current logo, Stitch tokens and authenticated shell intact while
connecting page designs to the FastAPI-backed application.

## Visual direction

Calm, high-clarity enterprise software: an off-white canvas ground, canvas
header/footer with hairline borders, charcoal text, and deep teal reserved as
the single brand and action signal, with marigold as a sparing accent. No dark
hero, gradients, glow or glass.
Use density where it helps people scan operational records; use open space to
separate page purpose from secondary controls. Product concepts must be
visibly distinguished from released, connected services.

## Color roles

- **Ink** (`#1C2420`) — headings and primary text.
- **Deep teal** (`#0F5C54`, `--brand` / `--primary`) — the single brand/action
  colour: primary actions, active navigation, focus ring and links.
- **Marigold** (`#E8A33D`) — sparing accent only (logo dot, highlights,
  "Coming soon" chips via its soft tint).
- **Canvas** — off-white (`#FAF7F2`) via the background tokens in
  `src/styles.css`; do not introduce a conflicting canvas colour.
- **Surface** (`#FFFFFF`) — forms, dialogs, data panels and cards, with subtle
  shadow only on product panels/cards.
- **Muted text** — the muted-foreground token; keep contrast AA.
- **Hairline** (`#E7E0D4`) — borders and low-emphasis internal dividers.
- Status colors retain their semantic roles: success `#16A34A`, warning
  `#F59E0B`, danger `#B42318`.

Avoid introducing a competing palette, decorative neon, or gradients that
obscure status. Existing branded gradients may remain where already approved.

## Typography

- **UI, body and display:** self-hosted Inter everywhere; display headings are Inter with tight tracking (`-0.02em` to `-0.04em`), not a second face. No webfont CDN links.
- **Code and identifiers:** preserve the system monospace stack used by the
  existing application.
- Use sentence-case labels, a compact heading scale, readable body leading,
  and tabular numerals for aligned metrics.

## Layout and components

- Preserve the current white header (hairline border), sidebar, workspace/project context,
  and original OraOne logo.
- Follow the layout, spacing, and gutter tokens in `DESIGN_SYSTEM.md`; cap
  reading widths while allowing operational tables to use the available
  canvas.
- Use borders and whitespace before adding elevation. Cards should express
  grouping or hierarchy, not decorate every element.
- Put form labels above inputs, helper text near the relevant control, and
  actionable validation beside the field.
- Empty, loading, unavailable, and error states must explain what is known and
  what the user can do next. Never fill missing service data with invented
  metrics or success states.
- Status badges must distinguish **active**, **planned**, and **long-term
  vision** consistently.

## Responsive and interaction rules

- Collapse multi-column content into a readable single column on narrow
  screens; no horizontal page overflow.
- Keep primary touch targets at least 44 px where practical and provide clear
  keyboard focus.
- Respect reduced-motion preferences. Motion should confirm user action, not
  continuously distract from task content.
- Detail routes must retain record identity in the URL and show an explicit
  unavailable state when that record is not available in the active workspace.

## Implementation boundary

Product 1 is the only active product. Products 2–9 are planned and Product 10
is the long-term vision. Their screens may be presented as design previews, but
must state that live services and data are not connected. Google integrations
remain separate Product 1 capabilities and must not be removed as part of this
product-status distinction.
