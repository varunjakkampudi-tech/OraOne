# Environment configuration

The environment variables are documented in one place:
[operations/CONFIGURATION.md](../operations/CONFIGURATION.md). It lists each variable with its
default, whether it is required, and whether the admin console can change it.

Templates to copy from: [`backend/.env.example`](../../backend/.env.example) and
[`.env.example`](../../.env.example) for development, and
[`.env.production.example`](../../.env.production.example) plus
[`backend/.env.production.example`](../../backend/.env.production.example) for
production. The production env-file contract is one name everywhere:
`.env.production` (Compose interpolation) plus `backend/.env.production`
(application settings) — never `.env` in production; `scripts/deploy-remote.sh`
and `docker-compose.prod.yml` both enforce this. Production settings are in
[HOSTINGER-DEPLOYMENT](../HOSTINGER-DEPLOYMENT.md) and [DEPLOYMENT](../operations/DEPLOYMENT.md).

Which AI model a plan allows is described in [PRODUCTS](PRODUCTS.md), section 6.
