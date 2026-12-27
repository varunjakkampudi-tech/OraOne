# CI pack: real-backend journey job

`e2e/journey.spec.ts` walks the whole product against a real backend
(sign-up gate, emailed-code sign-in, workspace, assistant, knowledge upload,
cited playground answer, widget publish, lead capture, inbox reply). It is
not in the default Playwright `testMatch`, because it needs services the
mocked browser job does not provide.

Everything the journey needs is now in the repository:

| Need               | Provided by                                                                                                                                          |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| Mail capture       | Mailpit service container; backend SMTP fallback with `SMTP_USE_SSL=false` and `SMTP_USE_STARTTLS=false` (plain SMTP, no login, no `RESEND_API_KEY`) |
| Code reading       | The spec reads Mailpit's `/api/v1/messages` API; the code is in the subject                                                                          |
| AI provider        | `e2e/support/openrouter-stub.mjs` via `OPENROUTER_BASE_URL`, fake key                                                                                |
| Seeded account     | `backend/scripts/seed_e2e_journey.py` (`E2E_JOURNEY_EMAIL`)                                                                                          |
| Database and cache | `pgvector/pgvector:pg16` and `redis:7-alpine` service containers, migrated                                                                           |

The workflow job is applied: `journey:` sits under `jobs:` in
`.github/workflows/ci.yml`, next to the `browser` job, with the same
services, environment and steps as the block below. This pack is kept as
the record of the job and for running the same stack locally (last
section); do not paste it again. Workflow files are changed through the
GitHub web UI in this repository's current setup. Action
versions below match the pins already in `ci.yml`; keep them in step when
Dependabot updates those. No repository secrets are needed — every value is
a throwaway CI-only constant, and the AI and mail providers are local stubs.

Whether `Real-backend journey` is a required status check in branch
protection is a GitHub setting that cannot be verified from this
repository. It is slower than the mocked browser job (it boots the full
stack); making it required once it has a green history remains the
recorded intent.

```yaml
jobs:
  journey:
    name: Real-backend journey (Mailpit + OpenRouter stub)
    runs-on: ubuntu-latest
    timeout-minutes: 30
    services:
      postgres:
        image: pgvector/pgvector:pg16
        env:
          POSTGRES_USER: oraone_admin
          POSTGRES_PASSWORD: oraone-ci-password
          POSTGRES_DB: oraone
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U oraone_admin -d oraone"
          --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]
        options: >-
          --health-cmd "redis-cli ping" --health-interval 5s --health-timeout 5s --health-retries 10
      mailpit:
        # Plain SMTP capture on 1025, HTTP API/UI on 8025.
        image: axllent/mailpit:v1.35.1
        ports: ["1025:1025", "8025:8025"]
    env:
      ENVIRONMENT: development
      JWT_SECRET_KEY: ci-only-jwt-secret-key-change-me-32-bytes-long
      DATABASE_URL: postgresql+asyncpg://oraone_admin:oraone-ci-password@127.0.0.1:5432/oraone
      ALEMBIC_DATABASE_URL: postgresql+psycopg2://oraone_admin:oraone-ci-password@127.0.0.1:5432/oraone
      REDIS_URL: redis://127.0.0.1:6379/0
      RUN_BACKGROUND_WORKERS: "false"
      # The seeded journey org is on the Business plan (Free allows one
      # project, and sign-in provisioning already uses it); free-access
      # mode would reset that grant back to Free.
      ORAONE_FREE_ACCESS_ONLY: "false"
      FRONTEND_URL: http://localhost:5173
      APP_URL: http://localhost:5173
      CORS_ORIGINS: http://localhost:5173
      # Mail: SMTP fallback into Mailpit. No RESEND_API_KEY, so Resend is
      # never tried; no SMTP login, Mailpit accepts plain SMTP.
      SMTP_HOST: 127.0.0.1
      SMTP_PORT: "1025"
      SMTP_USE_SSL: "false"
      SMTP_USE_STARTTLS: "false"
      SMTP_FROM: auth@example.com
      # AI: the in-repo stub. The key is fake and never leaves the runner.
      OPENROUTER_API_KEY: ci-stub-key
      OPENROUTER_BASE_URL: http://127.0.0.1:4010/v1
      E2E_JOURNEY_EMAIL: journey@example.com
      # httpx (via the openai SDK) cannot parse a bare ::1 entry in
      # NO_PROXY and fails client construction with "Invalid port".
      # Keep the loopback bypass, drop the IPv6 literal.
      NO_PROXY: localhost,127.0.0.1
      no_proxy: localhost,127.0.0.1
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce # v7.2.0
        with:
          node-version: "22"
      - uses: oven-sh/setup-bun@0c5077e51419868618aeaa5fe8019c62421857d6 # v2.2.0
        with:
          bun-version: "1.4.2"
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: backend/requirements-dev.txt
      - name: Install web dependencies
        run: bun install --frozen-lockfile
      - name: Install backend dependencies
        run: pip install -r backend/requirements-dev.txt
      - name: Install Chromium
        run: bunx playwright install --with-deps chromium
      - name: OpenRouter stub contract tests
        run: node --test e2e/support/openrouter-stub.test.mjs
      - name: Start OpenRouter stub and Mailpit wait
        run: |
          node e2e/support/openrouter-stub.mjs > openrouter-stub.log 2>&1 &
          for i in $(seq 1 30); do
            if curl -fsS http://127.0.0.1:4010/v1/health > /dev/null \
               && curl -fsS http://127.0.0.1:8025/api/v1/info > /dev/null; then
              echo "stub and Mailpit are up"
              exit 0
            fi
            sleep 2
          done
          echo "--- openrouter-stub log ---"
          cat openrouter-stub.log
          exit 1
      - name: Migrate and seed the journey account
        working-directory: backend
        run: |
          alembic upgrade head
          python scripts/seed_e2e_journey.py
      - name: Start backend and wait for readiness
        working-directory: backend
        run: |
          python -m uvicorn server:app --host 127.0.0.1 --port 8000 > ../backend.log 2>&1 &
          for i in $(seq 1 45); do
            code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/api/health/ready || true)
            echo "backend attempt $i: HTTP $code"
            if [ "$code" = "200" ]; then exit 0; fi
            sleep 2
          done
          echo "--- backend log ---"
          cat ../backend.log
          exit 1
      - name: Start web dev server and wait for it
        env:
          API_PROXY_TARGET: http://127.0.0.1:8000
        run: |
          bun run dev -- --port 5173 --strictPort > dev-server.log 2>&1 &
          for i in $(seq 1 90); do
            code=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:5173/ || true)
            echo "web attempt $i: HTTP $code"
            if [ "$code" = "200" ]; then exit 0; fi
            sleep 2
          done
          echo "--- dev server log ---"
          cat dev-server.log
          exit 1
      - name: Real-backend journey
        env:
          E2E_REAL_BACKEND: "1"
          E2E_OTP_MAILBOX_URL: http://127.0.0.1:8025
          E2E_BASE_URL: http://localhost:5173
        run: bunx playwright test --config e2e/journey.config.ts --project=1280
      - name: Print service logs on failure
        if: failure()
        run: |
          echo "--- backend log ---"
          cat backend.log 2>/dev/null || true
          echo "--- openrouter-stub log ---"
          cat openrouter-stub.log 2>/dev/null || true
          echo "--- dev server log ---"
          cat dev-server.log 2>/dev/null || true
      - name: Upload report on failure
        if: failure()
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: journey-report
          path: |
            playwright-report
            test-results
          retention-days: 7
```

## Running the same stack locally

With Postgres, Redis and Mailpit running (for example
`docker compose -f docker-compose.dev.yml up -d` for the first two, plus a
Mailpit container publishing 1025/8025), and the backend environment set as
in the job above:

```sh
node e2e/support/openrouter-stub.mjs &
cd backend && alembic upgrade head && python scripts/seed_e2e_journey.py
python -m uvicorn server:app --host 127.0.0.1 --port 8000 &
cd .. && API_PROXY_TARGET=http://127.0.0.1:8000 bun run dev -- --port 5173 &
E2E_REAL_BACKEND=1 E2E_JOURNEY_EMAIL=journey@example.com \
  E2E_OTP_MAILBOX_URL=http://127.0.0.1:8025 \
  bunx playwright test --config e2e/journey.config.ts --project=1280
```

Notes:

- Document processing runs as a background task inside the API process, so
  the journey does not need `worker.py` or `RUN_BACKGROUND_WORKERS=true`.
- The journey signs in once and shares that session across its steps; the
  60-second sign-in code cooldown therefore never blocks it. Re-running the
  journey within a minute of a previous run against the same backend can
  still hit that cooldown — wait, or restart the backend/Redis.
- A skip is not a pass: without `E2E_REAL_BACKEND=1`, the seeded email and
  the Mailpit URL, every journey test skips with the reason.
