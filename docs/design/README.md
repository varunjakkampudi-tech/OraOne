# OraOne product interface

> **Design system (Phase 2): Ink & Amber.** Deep ink navy carries text and primary
> actions; warm amber is the single brand accent; the ground is warm paper white.
> Typography is self-hosted Sora (display) + Inter (body). Tokens live in
> `src/styles.css` and `src/styles/design-system.css`; the logo component is
> `src/components/oraone/logo.tsx`. Where the older documents in this folder describe
> a blue/cyan palette or an external design-tool export, this note and the code win.

This folder records the design constraints and implementation boundary for the single authoritative OraOne application. Product 1 (OraOne AI Chat Platform) is the active implementation. Products 2–9 remain planned and Product 10 (OraOne OS) remains the long-term vision.

The earlier design export was a reference, not an application runtime. Its useful shell, authentication presentation, information architecture, and Product 1 URL vocabulary were integrated into `src/` while retaining the existing FastAPI contracts, PostgreSQL-backed identity and roles, project context, and website-widget SDK. The duplicate export, demo services, sample data, and generated dependencies are not part of the production repository.

## Documents

- [Design system and shell constraints](DESIGN_SYSTEM.md) (historical shell reference; palette superseded by Ink & Amber above)
- [Interface design rules](DESIGN.md) (same supersession note)

Visual review and automated checks are implementation evidence, not owner approval of every screen. Future design work must continue to preserve the real service boundary and truthful product availability.
