# CI pack: backend type/coverage gates and the journey job

> **Applied.** Every edit below is already in `.github/workflows/ci.yml`
> (backend checkout `fetch-depth: 0`, the mypy step, the coverage-gated
> tests step, the diff-cover step, and the `journey:` job). This pack is
> kept as the record of what was applied and why; do not re-apply it.
> Whether `Backend lint and tests` and `Real-backend journey` are required
> status checks in branch protection for `main` is a GitHub setting that
> cannot be verified from this repository — check it in GitHub.

Workflow files are changed through the GitHub web UI in this
repository's current setup, so this pack held the exact edits for
`.github/workflows/ci.yml`. Everything the gates need is already in
the repository: `mypy`, `pytest-cov` and `diff-cover` are in
`backend/requirements-dev.txt`, the coverage floor (`fail_under = 60`)
is in `backend/pyproject.toml`, and `mypy app` is clean locally.
Action pins below match the pins already in `ci.yml`; keep them in
step when Dependabot updates those. No repository secrets are needed.

The edits were applied in this order, in one web-UI edit of `ci.yml`:

1. Backend job checkout gains full history (diff-cover compares
   against the pull-request base):

   ```yaml
   steps:
     - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
       with:
         fetch-depth: 0
   ```

   (Only the backend job's checkout; the other jobs keep the default
   shallow checkout. The security job already uses `fetch-depth: 0`.)

2. Backend job gains a type-check step after `Ruff format check`:

   ```yaml
   - name: Type check (mypy)
     run: python -m mypy app
   ```

3. Backend `Tests` step becomes the coverage gate. `fail_under` in
   `backend/pyproject.toml` is the ratchet: it only ever moves up.

   ```yaml
   - name: Tests with coverage gate
     run: python -m pytest -q -p no:cacheprovider --cov=app --cov-report=xml --cov-report=term
   ```

4. Backend job gains a changed-code coverage gate on pull requests,
   after the tests step. New/changed backend lines must be at least
   80% covered even while the whole-package floor is lower:

   ```yaml
   - name: Changed-code coverage (diff-cover, pull requests)
     if: github.event_name == 'pull_request'
     run: |
       git fetch origin "${{ github.base_ref }}"
       diff-cover coverage.xml --compare-branch="origin/${{ github.base_ref }}" --fail-under=80
   ```

5. Add the `journey:` job from `docs/operations/CI-JOURNEY-PACK.md`
   under `jobs:`, next to the existing `browser` job (pins in that
   pack already match `ci.yml`).

The visual gate needs no workflow edit: `e2e/visual.spec.ts` is in
the Playwright `testMatch` and Linux baselines are committed under
`e2e/visual.spec.ts-snapshots/`, so the existing browser job
(390 + 768 + 1280 projects) compares them on every run. A deliberate layout
change updates baselines with
`bunx playwright test e2e/visual.spec.ts --update-snapshots` on Linux
and the new PNGs are reviewed like code.

After the first green run, `Backend lint and tests` (now including
mypy/coverage) and `Real-backend journey` were to be made required status
checks in branch protection for `main`; that setting lives in GitHub and
is not verified from this repository.
