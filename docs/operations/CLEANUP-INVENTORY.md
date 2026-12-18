# Code-cleanup inventory

Rewritten 2026-12-18 after re-running the grep/import evidence: most of the
December 2026 list has already been actioned, so this file now records only
what is still true. Re-run the evidence before acting — references change as
code lands.

## Done since the previous inventory

- Unused UI primitives `avatar`, `breadcrumb`, `card`, `checkbox`, `form`
  deleted; 28 unused frontend dependencies pruned, and `react-hook-form`
  removed 2026-12-18 (zero imports in `src/`).
- Unreferenced assets (`src/assets/oraone-team.jpg`, tour videos) and the 13
  unreferenced generated images deleted; `public/media/generated/` holds only
  the four referenced `solution-*.webp` files.
- Scripts `scripts/encode-webp.ts`, `scripts/capture-media.ts`,
  `backend/scripts/weekly_backup.py` and
  `backend/scripts/backup_restore_drill.py` deleted (superseded by
  `scripts/backup.sh` / `scripts/restore-drill.sh`).
- `backend/app/services/signed_webhook.py` deleted 2026-12-18: it was
  test-only; real webhook signing lives in
  `backend/app/services/webhook_service.py`.
- `requests` / `httpx2` moved to `backend/requirements-dev.txt` (no backend
  module imports either), so the runtime image no longer carries them.
- The superseded 19 October goal/spec set lives under
  `docs/governance/goals/archive/2026-10-19/`; the amended
  `docs/governance/goals/2026-10-20/` set stays in place.

## Still open (owner/engineering decision each)

| Item                                                                  | Evidence                                                                                                                                                                                           |
| --------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/components/ui/alert.tsx`                                         | No importer (`grep -rl 'components/ui/alert"' src e2e` → 0; only `alert-dialog` is used). Delete, or keep deliberately as a design-system primitive for planned screens.                           |
| `docs/assets/screenshots/product1-dashboard-local-2026-10-14.png`     | 148 KB October 2026 capture, referenced nowhere except this inventory. Archive or delete; do not publish (see [MEDIA-REVIEW](MEDIA-REVIEW.md)).                                                    |
| `docs/architecture/diagram.html` + `assets/oraone-complete-plan.webp` | Referenced from the architecture index / COMPLETE-PLAN, but the Mermaid diagrams in `docs/architecture/DIAGRAMS.md` are the maintained source. Decide whether the static overview is still wanted. |
| `scripts/generate-images.ts`                                          | Referenced in MEDIA-REVIEW as the prompt source for generated images — keep while those images exist.                                                                                              |
| `docs/CONFIGURATION.md`, `docs/guides/ENVIRONMENT.md`                 | Intentional pointer stubs to the canonical [operations/CONFIGURATION.md](CONFIGURATION.md) — verified, not duplication. Keep.                                                                      |

## Checked and clean (2026-12-18)

- Every remaining `src/components/ui/` primitive except `alert.tsx` has at
  least one importer.
- No `TODO` / `FIXME` / `XXX` markers in `src/` or `backend/app/`.
- Studio screenshot JPGs and old logo PNGs were deleted in Phase 2;
  MEDIA-REVIEW records that.
