# Performance gate and responsive images

## What exists

- `scripts/perf-gate.mjs` — dependency-free budget gate. It loads each
  route in Playwright Chromium at a 390px phone viewport and measures
  LCP, CLS, long-task time (TBT proxy), transferred bytes and request
  count from Resource Timing. Budgets are in `perf-budgets.json`; any
  breach exits non-zero.
- This is **not Lighthouse** and produces no Lighthouse score. It has no
  network/CPU throttling, so absolute timings are a local regression
  signal, not a field or lab score. Byte/request/CLS budgets are the
  stable part; timing budgets carry headroom for CI noise.
- Responsive photos (deferred, not yet shipped): 480w siblings
  (`<name>-480.webp`, roughly 70% smaller) with `srcSet`/`sizes` via
  `photoSrcSet` in `src/components/site/images.ts` are built and
  verified locally, but the binary variants cannot travel through the
  current text-only push route. They ship once uploaded through an
  approved binary route; until then public pages serve the existing
  full-size photos and `images.test.ts` on the shipped tree does not
  require the variants.

## Run it locally (production build, not dev)

```sh
bun run build
PORT=4173 HOST=127.0.0.1 node .output/server/index.mjs &
bun run perf:gate -- --base-url http://127.0.0.1:4173
```

(`vite preview` does not serve this Nitro build; use the command above.)

## Measured locally, 2 January 2027

Production build served on loopback, 390px viewport, no throttling:

| Route       | LCP   | CLS | Long-task | Transfer | Requests |
| ----------- | ----- | --- | --------- | -------- | -------- |
| `/`         | 396ms | 0   | 0ms       | 523KiB   | 36       |
| `/pricing`  | 372ms | 0   | 25ms      | 318KiB   | 49       |
| `/features` | 576ms | 0   | 19ms      | 381KiB   | 49       |
| `/compare`  | 504ms | 0   | 87ms      | 340KiB   | 43       |

Verified in the same local run (with the deferred variants present
locally): at 390px the browser selected the `-480.webp` variant for
the hero and card images (`currentSrc`). Shipped transfer will be
higher until the variants land.

Budgets (`perf-budgets.json`): LCP 2500ms, CLS 0.1, long-task 400ms,
transfer 900KiB, 60 requests. Tighten only from repeated measurements,
never from a single fast run.

## CI

Workflow files are changed through the GitHub web UI in this
repository's current setup (the app installation has no workflows
permission), so the CI job is prepared as a paste-ready patch in
`docs/operations/CI-PERF-PATCH.md` instead of editing
`.github/workflows/` here. Until it is applied, the gate is local-only
and must not be described as a CI check.

The seeded super-admin journey needs no such patch: it already runs in
the `journey:` job of `.github/workflows/ci.yml`. Locally,
`scripts/run-admin-journey-local.sh` wraps it (`--check` verifies the
setup without running tests or printing secrets).
