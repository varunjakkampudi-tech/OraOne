## What changed

<!-- Summary of the change and why. Work happens on `develop`; `main` is
     updated only when a release is ready. -->

## Checks run

<!-- Exact commands and results, for example:
     bun run format:check / lint / typecheck / test / build
     cd backend && ruff format --check . && ruff check . && python -m pytest -q -->

## Safety

- [ ] No secrets, credentials, real environment values or server details added
- [ ] No owner name in UI copy, placeholders, examples or documentation
- [ ] Tenant boundaries / RBAC / webhook verification considered (threat model
      included for auth, RBAC, webhooks, storage, provider calls, migrations)
- [ ] Production claims are backed by external evidence, not local tests alone
