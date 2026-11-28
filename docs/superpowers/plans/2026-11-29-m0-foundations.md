# M0 Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A fresh clone runs with `make dev`; a user can sign up, create a workspace and see an empty home screen; CI is green.

**Architecture:** Monorepo with a uv workspace (Python) and a pnpm workspace (JS). Postgres, Valkey, Keycloak and LiteLLM run in Docker. The API, worker and web app run natively in dev, and also have Dockerfiles behind a `full` compose profile. The API checks Keycloak JWTs against JWKS, maps users to workspaces, and writes every sensitive action to an append-only `audit_event` table in the same transaction as the action.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + asyncpg, Alembic, PyJWT, Arq | React 18, TypeScript, Vite, React Router, TanStack Query, oidc-client-ts, Tailwind | Postgres 16, Valkey 8, Keycloak 26, LiteLLM proxy | uv, pnpm 9, Node 22 LTS, ruff, mypy, pytest, ESLint, Prettier, Vitest, Playwright, pre-commit, gitleaks, GitHub Actions.

**Spec:** `docs/PROJECT_PLAN.md` (§10 M0, §7.1 AUTH-1..5, §8.1, §9, §11)

## Global Constraints

- Permissive licences only (MIT, Apache 2.0, BSD). Note each new dependency's licence in the commit/PR. No GPL, LGPL, AGPL, SSPL or RSAL.
  - Hence **Valkey** instead of Redis (Redis 7.4+ is RSAL/SSPL), and **asyncpg** instead of psycopg (LGPL). Both are recorded in ADRs.
- Docker memory for the whole stack must fit within 8 GB. Set container limits so they total 6 GB or less.
- Never commit secrets. `.env.example` holds placeholders only. gitleaks runs in pre-commit and CI.
- All data belongs to a workspace (AUTH-2). Role checks are enforced in the API, not only in the UI (AUTH-3).
- Audit events are append-only. The database rejects UPDATE and DELETE on `audit_event` (AUTH-5).
- Commits reference requirement IDs, for example `feat(api): AUTH-2 workspace isolation`. Push to `dev`.
- Python ≥3.12, Node 22 LTS, pnpm 9. Pin Docker image tags exactly (never `latest`).
- Sample data is synthetic only: fixed seed `20261129`, emails at `example.com`, phone numbers in the reserved `+971 50 000 xxxx` range.

## Review Focus

1. **Bad tokens.** An expired token, the wrong `iss`, the wrong `aud`, a bad signature or `alg=none` must get a 401 and never a 500. Tests go in Task 5.
2. **Cross-workspace access.** A user asking for a workspace they don't belong to must get a 404, not a 403, so workspace IDs can't be enumerated (AUTH-2). Tests go in Task 6.
3. **Keycloak unreachable.** If the JWKS fetch fails, the API must return 503 with a clear message, keep serving with cached keys when it has them, and never 500. Tests go in Task 5.
4. **Audit write fails.** If the audit insert fails, the action must roll back as well (one transaction). Tests go in Task 6.
5. **Workspace name input.** Empty, whitespace-only, more than 80 characters, or containing control characters must get a 422 with a plain-English message. Unicode such as Arabic names must be accepted. Tests go in Task 6.

---

## File structure

```
CLAUDE.md, README.md, Makefile, .editorconfig, .gitignore, .env.example
pyproject.toml            uv workspace root + ruff/mypy/pytest config
package.json, pnpm-workspace.yaml
.pre-commit-config.yaml, .gitleaks.toml
.github/workflows/ci.yml
docs/adr/001..010-*.md, docs/threat-model.md
apps/api/      pyproject.toml, src/storey_api/{main,config,db,models,auth,audit,workspaces,deps}.py, alembic/, tests/
apps/worker/   pyproject.toml, src/storey_worker/{main,jobs}.py, tests/
apps/web/      package.json, vite.config.ts, src/{main,App,auth,api}.tsx|ts, src/pages/{Callback,CreateWorkspace,Home}.tsx, src/**/*.test.tsx
infra/docker/  compose.yml, api.Dockerfile, worker.Dockerfile, web.Dockerfile
infra/keycloak/storey-realm.json
infra/litellm/config.yaml
samples/real-estate/generate.py, test_generate.py, data/*.csv, data/storey-sample.xlsx
tests/e2e/     package.json, playwright.config.ts, signup.spec.ts
```

`packages/*` are not created in M0 (YAGNI). Each one arrives in the milestone that needs it.

---

### Task 1: ADRs, threat model, plan updates (docs only)

**Files:** Create `docs/adr/0001-monorepo-uv-pnpm.md` … `docs/adr/0010-own-agent-loop.md`, `docs/adr/README.md` (index + template), `docs/threat-model.md`. Modify `docs/PROJECT_PLAN.md` §9.2, `CLAUDE.md` Stack line (Redis→Valkey, add asyncpg).

ADRs (format: Status, Context, Decision, Consequences):
1. Monorepo with uv + pnpm workspaces
2. Semantic layer is the only path to data
3. DuckDB on Parquet as the query engine; read-only, sandboxed sessions
4. Formulas: Lark grammar → type check → SQLGlot, never `eval`
5. Published extract: viewer and public chat reach only the frozen, pre-aggregated extract
6. LiteLLM gateway with routing by classification
7. Keycloak for OIDC identity
8. PostgreSQL metadata with an append-only audit log (DB trigger)
9. Valkey instead of Redis, and asyncpg instead of psycopg (licence policy)
10. Our own small tool-calling agent loop, no framework

Threat model v1: system diagram with trust boundaries (browser, API, worker, DuckDB, LiteLLM, providers, Keycloak, object storage), STRIDE table per component, OWASP LLM Top 10 (2025) mapped to controls, M0 status per control, residual risks and owner.

- [ ] Write ADRs and index; update plan §9.2 and CLAUDE.md
- [ ] Write threat model v1
- [ ] Commit `docs: M0 ADRs 001-010 and threat model v1` and push

### Task 2: Python workspace, API and worker skeletons, tooling

**Files:** root `pyproject.toml`, `Makefile`, `.editorconfig`, `.gitignore`, `.env.example`, `.pre-commit-config.yaml`, `.gitleaks.toml`, `apps/api/pyproject.toml`, `apps/api/src/storey_api/{main,config}.py`, `apps/api/tests/test_health.py`, `apps/worker/pyproject.toml`, `apps/worker/src/storey_worker/{main,jobs}.py`, `apps/worker/tests/test_jobs.py`

**Interfaces:**
- Produces: `storey_api.main:app` (FastAPI); `storey_api.config.Settings` (pydantic-settings, env prefix `STOREY_`, fields `database_url`, `valkey_url`, `oidc_issuer`, `oidc_audience`, `oidc_jwks_url`, `cors_origins: list[str]`); `storey_worker.main.WorkerSettings` (Arq); `async def ping(ctx: dict) -> str` returning `"pong"`.
- Make targets: `install`, `lint` (ruff check + ruff format --check + mypy --strict + eslint + prettier --check), `typecheck`, `test`, `infra-up`, `infra-down`, `dev`, `e2e`.

- [ ] Write `test_health.py`: `GET /healthz` → 200 `{"status":"ok"}`; response has headers `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`
- [ ] Write `test_jobs.py`: `await ping({}) == "pong"`
- [ ] Run `uv run pytest` → FAIL; implement; → PASS
- [ ] `make lint` passes; `pre-commit run --all-files` passes
- [ ] Commit `chore: M0 python workspace, api and worker skeletons` (licence notes: fastapi MIT, uvicorn BSD, pydantic(-settings) MIT, arq MIT, pytest MIT, ruff MIT, mypy MIT)

### Task 3: Web app skeleton

**Files:** `package.json` (root; devDeps `concurrently`), `pnpm-workspace.yaml`, `apps/web/*` (Vite React TS, Tailwind, ESLint flat config, Prettier), `apps/web/src/App.test.tsx`

- [ ] Write `App.test.tsx`: renders the text "Storey" with a "Sign in" button when unauthenticated
- [ ] `pnpm -r test` → FAIL; implement; → PASS; `pnpm -r lint && pnpm -r typecheck && pnpm -r build` pass
- [ ] Commit `chore: M0 web skeleton` (react MIT, vite MIT, tailwindcss MIT, vitest MIT, @testing-library/react MIT, concurrently MIT)

### Task 4: Docker dev stack

**Files:** `infra/docker/compose.yml`, `infra/docker/{api,worker,web}.Dockerfile`, `infra/keycloak/storey-realm.json`, `infra/litellm/config.yaml`, `scripts/infra-check.sh`

Services and memory limits (total 5.5 GB):
| Service | Image | Limit | Notes |
|---|---|---|---|
| postgres | `postgres:16.x-alpine` | 768m | databases `storey`, `storey_test`, `keycloak` via init script |
| valkey | `valkey/valkey:8.x-alpine` | 256m | |
| keycloak | `quay.io/keycloak/keycloak:26.x` | 1536m | `start-dev --import-realm`, Postgres-backed |
| litellm | `ghcr.io/berriai/litellm:<pinned>` | 1g | no DB; one `ollama/*` route to host for the local path; no cloud keys |
| api, worker, web | local Dockerfiles | 512m each | `profiles: [full]` only |

Realm `storey`: self-registration on, email as username, verify-email off in dev, public client `storey-web` (PKCE S256, redirect `http://localhost:5173/*`), audience mapper adding `storey-api` to access tokens, access-token lifespan 5 min. Google IdP is listed but disabled in dev (needs secrets; documented in README).

- [ ] Write `scripts/infra-check.sh`: waits for all healthchecks, then checks `pg_isready`, `valkey-cli ping`, the Keycloak `/realms/storey/.well-known/openid-configuration` returns 200, and LiteLLM `/health/liveliness` returns 200; exits non-zero on failure
- [ ] `make infra-up && scripts/infra-check.sh` → all OK; `docker stats --no-stream` total ≤ 6 GB
- [ ] `docker compose --profile full build` succeeds
- [ ] Commit `chore(infra): M0 compose dev stack`

### Task 5: Database, models and token verification (AUTH-1, AUTH-4)

**Files:** `apps/api/src/storey_api/{db,models,auth}.py`, `apps/api/alembic/**`, `apps/api/tests/{conftest,test_models,test_auth}.py`

**Interfaces:**
- `db.get_session() -> AsyncIterator[AsyncSession]` (one transaction per request; commit on success, rollback on exception)
- Models (UUIDv7 primary keys, `created_at timestamptz`): `User(id, oidc_sub unique, email, display_name)`, `Workspace(id, name, created_by)`, `Membership(user_id, workspace_id, role: Role)` with PK (user_id, workspace_id), `AuditEvent(id, occurred_at, actor_user_id null, workspace_id null, action, target_type, target_id, request_id, ip, user_agent, metadata jsonb)`
- `class Role(StrEnum): OWNER, EDITOR, STEWARD, VIEWER`
- `auth.verify_token(token: str) -> TokenClaims` (`sub`, `email`, `name`, `sid`); checks RS256 only, `iss`, `aud`, `exp`, `nbf`, 30 s leeway. JWKS is cached for 10 min, with one refetch on an unknown `kid`.
- `deps.current_user(...) -> User`: upserts the user by `oidc_sub`.
- Alembic migration `0001` creates the tables plus trigger `audit_event_append_only`, which raises an exception on UPDATE and DELETE.

Tests run against `storey_test`. conftest runs migrations once and wraps each test in a rolled-back transaction. Token tests use a locally generated RSA key and a stubbed JWKS endpoint (respx).

- [ ] Write `test_models.py`: `UPDATE audit_event` and `DELETE FROM audit_event` each raise; inserting a duplicate membership raises IntegrityError
- [ ] Write `test_auth.py`: valid token → claims; expired, wrong iss, wrong aud, bad signature, `alg=none`, HS256 → `401`; JWKS endpoint down with no cache → `503 {"detail":"Identity provider unavailable"}`; JWKS down with a warm cache → still verifies; unknown kid → one refetch
- [ ] FAIL → implement → PASS; `alembic upgrade head` and `downgrade base` both work
- [ ] Commit `feat(api): AUTH-1 AUTH-4 metadata models and OIDC token verification` (sqlalchemy MIT, asyncpg Apache-2.0, alembic MIT, pyjwt MIT, cryptography Apache-2.0/BSD, httpx BSD, respx BSD)

### Task 6: Workspaces API, RBAC and audit (AUTH-2, AUTH-3, AUTH-5)

**Files:** `apps/api/src/storey_api/{audit,workspaces,deps}.py`, `apps/api/src/storey_api/main.py`, `apps/api/tests/{test_audit,test_workspaces}.py`

**Interfaces:**
- `RequestContextMiddleware`: sets a contextvar with `request_id` (accepts an incoming `X-Request-ID` only if it is a valid UUID, otherwise generates one), client IP and user agent; echoes `X-Request-ID` back.
- `audit.record(session: AsyncSession, action: str, *, actor: User | None, workspace_id: UUID | None, target_type: str | None = None, target_id: str | None = None, metadata: dict | None = None) -> None`: same session, so it lives in the same transaction as the action.
- `deps.require_role(*roles: Role)`: dependency taking path `workspace_id`; non-member → 404 `"Workspace not found"`; member without the role → 403.
- Endpoints:
  - `GET /me` → `{user:{id,email,display_name}, workspaces:[{id,name,role}]}`. Records `user.login` the first time it sees each token `sid`, deduplicated via Valkey key `login:{sid}` with a 12 h TTL.
  - `POST /workspaces {name}` → 201 `{id,name,role:"owner"}`; creates the membership; audit `workspace.create`.
  - `GET /workspaces/{id}` → `{id,name,role}` for any member.
- `WorkspaceCreate.name`: trimmed, 1–80 characters, no control characters, Unicode allowed.

- [ ] Write `test_workspaces.py`: create → 201 with owner role and an audit row; user B `GET` on A's workspace → 404; viewer on an owner-only test route → 403; names `""`, `"   "`, 81 chars, `"a\x00b"` → 422; `"مكتب دبي"` → 201; `/me` lists only your own workspaces
- [ ] Write `test_audit.py`: when `audit.record` is patched to raise, `POST /workspaces` → 500 and no workspace row exists; `/me` twice with the same `sid` → one `user.login` row; `X-Request-ID` is echoed and stored on the audit row
- [ ] FAIL → implement → PASS; coverage for `storey_api` ≥ 80%
- [ ] Commit `feat(api): AUTH-2 AUTH-3 AUTH-5 workspaces, RBAC and audit middleware` (redis-py MIT, used as the Valkey client)

### Task 7: Web sign-up, workspace creation and empty home

**Files:** `apps/web/src/{auth.ts,api.ts,App.tsx}`, `apps/web/src/pages/{Callback,CreateWorkspace,Home}.tsx`, tests alongside

**Interfaces:**
- `auth.ts`: `UserManager` from oidc-client-ts (authority = `VITE_OIDC_ISSUER`, client `storey-web`, PKCE, tokens in memory via `InMemoryWebStorage`, silent renew); `signIn()`, `signUp()` (same redirect with `prompt=create`, which Keycloak 26 maps to its registration page), `signOut()`, `getAccessToken()`.
- `api.ts`: `fetchMe()`, `createWorkspace(name)` using a Bearer token; TanStack Query hooks `useMe()` and `useCreateWorkspace()`.
- Routes: `/` → Sign in / Sign up when logged out; `/callback`; if `me.workspaces` is empty → `/workspaces/new`; otherwise `/w/:id` → Home (workspace name in the header, empty state "No dashboards yet").

- [ ] Write tests (msw mocks the API): logged out → Sign in and Sign up buttons; logged in with no workspaces → redirect to the create form; submitting a blank name shows an inline error and makes no request; a successful create lands on Home showing the workspace name and "No dashboards yet"; a 503 from the API shows "Sign-in service unavailable, try again shortly"
- [ ] FAIL → implement → PASS; axe check (vitest-axe) on each page has no violations
- [ ] Commit `feat(web): AUTH-1 sign-up, workspace creation and empty home` (oidc-client-ts Apache-2.0, @tanstack/react-query MIT, react-router MIT, msw MIT, vitest-axe MIT)

### Task 8: Synthetic real estate samples

**Files:** `samples/real-estate/generate.py`, `samples/real-estate/test_generate.py`, `samples/real-estate/data/{transactions,listings,projects,leads}.csv`, `samples/real-estate/data/storey-sample.xlsx`, `samples/real-estate/README.md`

**Interfaces:** `generate(seed: int = 20261129, out_dir: Path) -> dict[str, Path]`. Stdlib `random` plus openpyxl only. Fictional communities and developers (no real names).

Shapes:
- projects 40 rows (project_id, name, developer, community, launch_date, units_total, status)
- listings 3,000 rows
- transactions 20,000 rows (txn_id, project_id, unit_type, bedrooms, area_sqft, price_aed, txn_date 2023-01..2026-10, status Sold/Cancelled, buyer_nationality)
- leads 5,000 rows (lead_id, synthetic name, email@example.com, phone in the reserved range, source, project_id, created_at, stage)

The xlsx has one clean sheet per table. M1 adds the edge-case workbook.

- [ ] Write `test_generate.py`: two runs with the same seed give identical SHA-256 per file; row counts are as above; every email ends with `@example.com`; foreign keys resolve; prices are > 0
- [ ] FAIL → implement → PASS; commit the generated data (CSVs plus xlsx under 10 MB in total)
- [ ] Commit `feat(samples): M0 synthetic real estate datasets` (openpyxl MIT)

### Task 9: CI and end-to-end sign-up test

**Files:** `.github/workflows/ci.yml`, `tests/e2e/{package.json,playwright.config.ts,signup.spec.ts}`, `README.md` (quickstart: prerequisites, `make install`, `make dev`, URLs), `CLAUDE.md` Commands section

CI jobs, run on push to `dev`/`uat`/`main` and on PRs:
- `python`: uv sync, ruff, mypy --strict, pytest with a postgres:16 + valkey service, coverage ≥ 80%
- `web`: pnpm install --frozen-lockfile, lint, typecheck, vitest, build
- `secrets`: gitleaks
- `deps`: pip-audit, `pnpm audit --prod --audit-level high`
- `e2e`: compose infra up, run api and web, then Playwright

Permissions are `contents: read`. Actions are pinned to commit SHAs.

- [ ] Write `signup.spec.ts`: open `/` → Sign up → register a random `e2e-<uuid>@example.com` in Keycloak → land on create workspace → enter "E2E Realty" → Home shows "E2E Realty" and "No dashboards yet"
- [ ] `make e2e` passes locally
- [ ] Push to `dev`; all CI jobs are green
- [ ] Fill in the CLAUDE.md Commands section and the README quickstart
- [ ] Commit `ci: M0 pipeline and e2e sign-up flow` (@playwright/test Apache-2.0)

### M0 exit check

- [ ] Fresh clone in a temporary directory → `make install && make dev` → sign up, create workspace, see the empty home
- [ ] CI is green on `dev`; record a short demo
