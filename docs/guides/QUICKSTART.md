# Quickstart

This guide runs OraOne Product 1 on your machine: the web app, the API and the
local database.

## Prerequisites

- Bun 1.4 or later (`bun.lock` pins every web dependency)
- Node.js 22 or later (the production build runs on Node)
- Python 3.11 or later (3.12 is used in CI)
- Docker, for PostgreSQL and Redis

## 1. Start the database and cache

```bash
docker compose -f docker-compose.dev.yml up -d postgres redis
```

If another local stack already uses ports 5433 or 6379, set
`POSTGRES_HOST_PORT` and `REDIS_HOST_PORT` first, and update `backend/.env` to match.

## 2. Configure and start the API

```bash
cd backend
cp .env.example .env
```

Edit `backend/.env`:

- set `JWT_SECRET_KEY` (generate it with the command shown in the file)
- set `ALLOW_DEV_PASSWORD_LOGIN=true` for local testing
- set `OPENROUTER_API_KEY` to enable assistant replies

Then install, migrate, seed the local accounts and start the server:

```bash
python -m venv .venv
# Linux/macOS: .venv/bin/python — Windows: .venv/Scripts/python
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/seed_dev_users.py
.venv/bin/python -m uvicorn server:app --reload --port 8000
```

## 3. Start the web application

In a second terminal, from the repository root:

```bash
bun install
bun run dev
```

Open <http://localhost:5173>. The dev server forwards `/api` to port 8000.

## Local accounts

The seed script creates two generic local accounts: `dev@oraone.in` (user) and
`admin@oraone.in` (platform owner / super admin). No password for them is stored
in this repository. Set `SEED_DEV_PASSWORD` and `SEED_ADMIN_PASSWORD` in
`backend/.env` before seeding (at least 12 characters each), or let the script
generate random passwords and print them once at seed time — save those in a
password manager, because re-running the script resets them.

These accounts exist only in development. The seed script refuses to run unless
`ENVIRONMENT` is explicitly `development`, and password sign-in for them through
`POST /api/auth/dev-login` is refused in every other environment.

Email sign-in codes are sent through Resend when `RESEND_API_KEY` is
configured, with SMTP (`SMTP_HOST`) as the fallback; with neither configured,
no code is sent.
