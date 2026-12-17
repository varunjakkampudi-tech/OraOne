# Code-cleanup inventory (list only)

Candidates found by grep/import evidence in December 2026 (Phase 5 docs pass).
**Nothing in this list has been deleted.** Each item needs an owner/engineering
decision and a test run before removal; some may be kept deliberately (for
example design-system primitives kept for planned screens). Re-run the evidence
commands before acting — references change as code lands.

## Unused UI primitives (`src/components/ui/`)

No importer outside the file itself (`grep -rl "components/ui/<name>" src e2e`):

| File                               | Importers                           |
| ---------------------------------- | ----------------------------------- |
| `src/components/ui/alert.tsx`      | 0 (only `alert-dialog` is imported) |
| `src/components/ui/avatar.tsx`     | 0                                   |
| `src/components/ui/breadcrumb.tsx` | 0                                   |
| `src/components/ui/card.tsx`       | 0                                   |
| `src/components/ui/checkbox.tsx`   | 0                                   |
| `src/components/ui/form.tsx`       | 0                                   |

Used and therefore not candidates: `alert-dialog`, `badge`, `button`, `dialog`,
`input`, `label`, `sheet`, `skeleton`, `switch`, `table`, `textarea`.

## Unreferenced assets

No reference to the filename anywhere in `src/`, `docs/`, `e2e/` or `scripts/`:

| File                                                              | Size                                                                         |
| ----------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `src/assets/oraone-team.jpg`                                      | 148 KB                                                                       |
| `src/assets/oraone-tour.mp4`                                      | 233 KB                                                                       |
| `src/assets/oraone-tour.webm`                                     | 343 KB                                                                       |
| `docs/assets/screenshots/product1-dashboard-local-2026-10-14.png` | 148 KB (October 2026 capture; README no longer shows it — archive or delete) |

## Generated images not referenced by the public site

Only the four `solution-*.webp` files are referenced
(`src/components/site/images.ts`). These exist in `public/media/generated/` but
nothing references them; they are still publicly reachable by URL if deployed.
See [MEDIA-REVIEW](MEDIA-REVIEW.md) — do not reference them publicly until the
owner has viewed them; deleting them is the cleaner option.

`hero-home.webp`, `hero-product.webp`, `feature-widget.webp`,
`feature-knowledge.webp`, `feature-inbox.webp`, `feature-leads.webp`,
`use-dental.webp`, `use-plumbing.webp`, `use-fitness.webp`, `use-shop.webp`,
`use-legal.webp`, `use-letting.webp`, `about-mission.webp` (13 files, ~246 KB).

## Dependencies with no import in `src/`, `e2e/` or config files

Checked by searching the package name across `src/`, `e2e/`, `vite.config.ts`,
`vitest.config.ts`, `playwright.config.ts` and `eslint.config.js`. Removing a
dependency also means updating `bun.lock` and re-running install + tests.

- Radix primitives matching the unused UI components and other unbuilt
  primitives: `@radix-ui/react-accordion`, `-aspect-ratio`, `-collapsible`,
  `-context-menu`, `-dropdown-menu`, `-hover-card`, `-menubar`,
  `-navigation-menu`, `-popover`, `-progress`, `-radio-group`, `-scroll-area`,
  `-select`, `-separator`, `-slider`, `-tabs`, `-toggle`, `-toggle-group`,
  `-tooltip` (19 packages).
- `cmdk`, `embla-carousel-react`, `input-otp`, `react-day-picker`,
  `react-resizable-panels`, `sonner`, `vaul`.
- Verify before touching (tooling may reference them indirectly):
  `@tanstack/router-plugin` (build plugin wiring), `@types/node`,
  `@types/react`, `@types/react-dom` (type packages are used implicitly by
  `tsc`), `eslint-config-prettier` (may be referenced by name in ESLint flat
  config composition).

## Scripts

| File                         | Evidence                                                                                                                                                  |
| ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scripts/encode-webp.ts`     | No reference in `package.json`, `.github/`, `docs/` or `README.md` — candidate                                                                            |
| `scripts/capture-media.ts`   | Referenced only in `docs/operations/CONFIGURATION.md`; its output (studio screenshots) was deleted in Phase 2 — decide keep-for-future-captures or delete |
| `scripts/generate-images.ts` | Referenced in MEDIA-REVIEW as the prompt source for generated images — keep while those images exist                                                      |

## Documentation duplication (historical, keep-or-archive decision)

- `docs/governance/goals/2026-10-19/` and `docs/governance/goals/2026-10-20/`
  hold near-duplicate October goal/spec sets (416 KB total; file hashes differ,
  so they are revisions, not exact copies). Candidates to move under
  `docs/archive/` with a superseded banner, like `docs/archive/2026-10-stage-a/`.
- `docs/architecture/diagram.html` + `docs/architecture/assets/oraone-complete-plan.webp`:
  referenced from the architecture index / COMPLETE-PLAN, but the Mermaid
  diagrams in `docs/architecture/DIAGRAMS.md` are the maintained source. Decide
  whether the static overview is still wanted.
- `docs/CONFIGURATION.md` and `docs/guides/ENVIRONMENT.md` are intentional
  pointer stubs to the single canonical
  [operations/CONFIGURATION.md](CONFIGURATION.md) — verified, not duplication.
  Keep.

## Checked and clean

- Every non-route `src/**/*.ts(x)` module stem is referenced somewhere in
  `src/` or `e2e/` (no wholly orphaned modules found by that check).
- No `TODO` / `FIXME` / `XXX` markers in `src/` or `backend/app/`.
- Studio screenshot JPGs and old logo PNGs were already deleted in Phase 2;
  MEDIA-REVIEW now records that.
