# Storey

*Your data, beautifully told. Just ask.*

No-code builder for website-quality dashboards with a governed, data-only chat assistant. First vertical: real estate.

- What we are building and why: [`docs/PROJECT_PLAN.md`](docs/PROJECT_PLAN.md)
- Architecture decisions: [`docs/adr/`](docs/adr/README.md)
- Threat model: [`docs/threat-model.md`](docs/threat-model.md)

## Quickstart

Prerequisites: [uv](https://docs.astral.sh/uv/), Node 22+ with pnpm 10, and Docker (OrbStack or Docker Desktop with 6–8 GB of memory).

```bash
make install   # creates .env from .env.example, installs Python + JS deps and git hooks
make dev       # starts Postgres, Valkey, Keycloak, LiteLLM in Docker, migrates, runs api + worker + web
```

Then open http://localhost:5173, choose **Create an account**, and create your first workspace.

| Service | URL |
|---|---|
| Web app | http://localhost:5173 |
| API (OpenAPI docs at `/docs`) | http://localhost:8000 |
| Keycloak admin (user `admin`, password from `.env`) | http://localhost:8080 |
| LiteLLM gateway | http://localhost:4000 |

## Everyday commands

| Command | What it does |
|---|---|
| `make lint` | ruff, ESLint and Prettier checks |
| `make typecheck` | mypy (strict) and tsc |
| `make test` | pytest (needs `make infra-up`) and Vitest |
| `make e2e` | Playwright sign-up flow (needs `make infra-up && make migrate`) |
| `make infra-up` / `make infra-down` / `make infra-check` | manage the Docker dev stack |
| `make migrate` | apply Alembic migrations |
| `make samples` | regenerate the synthetic real estate datasets |

## Layout

```
apps/api       FastAPI service          apps/worker   Arq background jobs
apps/web       React builder/viewer     infra/        Docker, Keycloak realm, LiteLLM config
samples/       synthetic datasets       tests/e2e     Playwright tests
docs/          plan, ADRs, threat model
```

## Notes

- Google sign-in is configured but disabled in dev. To enable it, add a Google OAuth client in the Keycloak admin console (realm `storey` → Identity providers → google).
- Never commit secrets or real customer data. gitleaks runs in pre-commit and CI.
- Only permissive licences (MIT, Apache 2.0, BSD). See ADR 0009 for why we use Valkey and asyncpg.
