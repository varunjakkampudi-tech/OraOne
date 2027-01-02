# CI pack: performance budget gate job (prepared, not applied)

`scripts/perf-gate.mjs` + `perf-budgets.json` are in the repository and
verified locally (see `docs/operations/PERF-GATE.md`). The workflow job
below is **not applied**: workflow files are changed through the GitHub
web UI in this repository's current setup because the app installation
has no workflows permission, and a push touching `.github/workflows/`
would be rejected. Paste the job under `jobs:` in
`.github/workflows/ci.yml` through the web UI to enable it. Action pins
match the ones already in `ci.yml`; keep them in step with Dependabot.

No secrets are needed. The gate measures the production build on
loopback at a 390px viewport; it is not Lighthouse and has no
throttling, so treat timing budgets as regression signals.

```yaml
perf:
  name: Performance budget gate (390px)
  runs-on: ubuntu-latest
  timeout-minutes: 15
  steps:
    - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    - uses: oven-sh/setup-bun@0c5077e51419868618aeaa5fe8019c62421857d6 # v2.2.0
      with:
        bun-version: "1.4.2"
    - name: Install web dependencies
      run: bun install --frozen-lockfile
    - name: Install Chromium
      run: bunx playwright install --with-deps chromium
    - name: Build production bundle
      run: bun run build
    - name: Serve build and run perf gate
      run: |
        PORT=4173 HOST=127.0.0.1 node .output/server/index.mjs > perf-server.log 2>&1 &
        for i in $(seq 1 45); do
          code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:4173/ || true)
          if [ "$code" = "200" ]; then break; fi
          sleep 2
        done
        node scripts/perf-gate.mjs --base-url http://127.0.0.1:4173 --json perf-results.json
    - name: Print server log on failure
      if: failure()
      run: cat perf-server.log 2>/dev/null || true
    - name: Upload perf results
      if: always()
      uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
      with:
        name: perf-results
        path: perf-results.json
        retention-days: 7
        if-no-files-found: ignore
```

Whether this becomes a required status check is a branch-protection
setting that cannot be verified from the repository; make it required
only after it has a green history, per the journey job precedent.
