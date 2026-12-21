# OraOne product interface

> **Design system: Theme v3 — white / ink / indigo** (owner-selected 18 December
> 2026, the "Muse 1" Stripe-like direction; applied across marketing and Studio).
> White ground (`#fff` / `#FAFAFC`), near-black ink text (`#0A0E1A`), indigo
> (`#4F46E5`) as the single brand/action colour, hairline borders, subtle shadow
> only on product panels/cards, 8–12px radius. No amber, no dark hero, no
> gradients/glow/glass. Typography is self-hosted Inter everywhere (display headings
> are Inter with tight tracking). Tokens live in `src/styles.css` and
> `src/styles/design-system.css`; the logo component is
> `src/components/oraone/logo.tsx` (indigo tile, white "O" ring and dot). Theme v3
> supersedes the Phase 2 Ink & Amber system (and the older blue/cyan palette and
> external design-tool export described below); where older documents in this folder
> conflict, this note and the code win.

This folder records the design constraints and implementation boundary for the single authoritative OraOne application. Product 1 (OraOne AI Chat Platform) is the active implementation. Products 2–7 and 9 have code at their portfolio statuses (none live for customers) and Product 10 (OraOne OS) remains the long-term vision.

The earlier design export was a reference, not an application runtime. Its useful shell, authentication presentation, information architecture, and Product 1 URL vocabulary were integrated into `src/` while retaining the existing FastAPI contracts, PostgreSQL-backed identity and roles, project context, and website-widget SDK. The duplicate export, demo services, sample data, and generated dependencies are not part of the production repository.

## Documents

- [Design system and shell constraints](DESIGN_SYSTEM.md) (historical shell reference; palette superseded by Theme v3 above)
- [Interface design rules](DESIGN.md) (same supersession note)

Visual review and automated checks are implementation evidence, not owner approval of every screen. Future design work must continue to preserve the real service boundary and truthful product availability.
