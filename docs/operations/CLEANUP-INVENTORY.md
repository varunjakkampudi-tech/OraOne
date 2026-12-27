# Code-cleanup inventory

Rewritten 2026-12-18 after re-running the grep/import evidence: most of the
December 2026 list has already been actioned, so this file now records only
what is still true. Re-run the evidence before acting — references change as
code lands.

## Done since the previous inventory

- Unused UI primitives `avatar`, `breadcrumb`, `card`, `checkbox`, `form`
  deleted; 28 unused frontend dependencies pruned, and `react-hook-form`
  removed 2026-12-18 (zero imports in `src/`).
- Unreferenced assets (`src/assets/oraone-team.jpg`, tour videos) and all
  generated images deleted, including the last four
  `public/media/generated/solution-*.webp` files and their
  `scripts/generate-images.ts` generator once the public site moved to
  photography; `public/media/` now holds only `photos/`.
- Scripts `scripts/encode-webp.ts`, `scripts/capture-media.ts`,
  `backend/scripts/weekly_backup.py` and
  `backend/scripts/backup_restore_drill.py` deleted (superseded by
  `scripts/backup.sh` / `scripts/restore-drill.sh`).
- `backend/app/services/signed_webhook.py` deleted 2026-12-18: it was
  test-only; real webhook signing lives in
  `backend/app/services/webhook_service.py`.
- `requests` / `httpx2` moved to `backend/requirements-dev.txt` (no backend
  module imports either), so the runtime image no longer carries them.
- The `alert-dialog` primitive is used (admin panels import it); re-add a
  deleted primitive only with a screen that uses it.
- 2026-12-18: unreferenced October capture from a superseded theme deleted;
  the media-review rule is that such captures are not published.
- The superseded 19 October goal/spec set is recorded in
  `docs/governance/goals/archive/README.md` (the `2026-10-19/` directory
  itself is not in this checkout — only that README is); the amended
  `docs/governance/goals/2026-10-20/` set stays in place.

## Still open (owner/engineering decision each)

| Item                                                                  | Evidence                                                                                                                                                                                           |
| --------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `docs/architecture/diagram.html` + `assets/oraone-complete-plan.webp` | Referenced from the architecture index / COMPLETE-PLAN, but the Mermaid diagrams in `docs/architecture/DIAGRAMS.md` are the maintained source. Decide whether the static overview is still wanted. |
| `docs/CONFIGURATION.md`, `docs/guides/ENVIRONMENT.md`                 | Intentional pointer stubs to the canonical [operations/CONFIGURATION.md](CONFIGURATION.md) — verified, not duplication. Keep.                                                                      |

## Checked and clean (2026-12-18)

- Every remaining `src/components/ui/` primitive has at least one importer.
- No `TODO` / `FIXME` / `XXX` markers in `src/` or `backend/app/`.
- Studio screenshot JPGs and old logo PNGs were deleted in Phase 2;
  MEDIA-REVIEW records that.
