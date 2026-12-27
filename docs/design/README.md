# OraOne product interface

> **Design system: Stitch theme (deep teal / marigold / canvas)**
> (owner-approved 23 December 2026; applied across marketing and Studio).
> Off-white canvas (`#FAF7F2`), white cards, charcoal text (`#1C2420`), deep
> teal (`#0F5C54`) as the single brand/action colour, marigold (`#E8A33D`) as a
> sparing accent, hairline borders (`#E7E0D4`), 12–16px radius, soft shadow on
> cards only. No gradients/glow/glass. Typography is self-hosted Inter
> everywhere (display headings are Inter with tight tracking). Tokens live in
> `src/styles.css` and `src/styles/selected-2026.css` (full table in
> [../stitch-ui-tokens.md](../stitch-ui-tokens.md)); the public-site logo
> component is `src/components/site/Brand.tsx` (teal O-ring, white ring,
> marigold dot). The Stitch theme supersedes Theme v3 (white/ink/indigo), the
> Phase 2 Ink & Amber system and the older palettes described below; where
> older documents in this folder conflict, this note and the code win.

This folder records the design constraints and implementation boundary for the single authoritative OraOne application. Product 1 (OraOne AI Chat Platform) is the active implementation. Products 2–7 and 9 have code at their portfolio statuses (none live for customers) and Product 10 (OraOne OS) remains the long-term vision.

The earlier design export was a reference, not an application runtime. Its useful shell, authentication presentation, information architecture, and Product 1 URL vocabulary were integrated into `src/` while retaining the existing FastAPI contracts, PostgreSQL-backed identity and roles, project context, and website-widget SDK. The duplicate export, demo services, sample data, and generated dependencies are not part of the production repository.

## Documents

- [Design system and shell constraints](DESIGN_SYSTEM.md) (historical shell reference; palette superseded by the Stitch theme above)
- [Interface design rules](DESIGN.md) (same supersession note)

Visual review and automated checks are implementation evidence, not owner approval of every screen. Future design work must continue to preserve the real service boundary and truthful product availability.
