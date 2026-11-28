# Storey

No-code builder for website-quality dashboards with a governed, data-only chat assistant. Dashboards publish to invited viewers or the public. First vertical: real estate.

Read `docs/PROJECT_PLAN.md` before starting any task. Architecture decisions are in `docs/adr/`. The threat model is in `docs/threat-model.md`.

## Non-negotiables

- Privacy, compliance, data sovereignty and Responsible AI come before features.
- The semantic layer (`packages/semantic`) is the only path to data. The canvas, formulas and the agent all compile through it. Never write raw SQL around it.
- The LLM never receives row-level data unless the dataset explicitly allows it.
- Public and viewer chat can only query the published extract.
- Formulas are parsed and compiled (Lark to SQLGlot). Never use `eval` and never run them in the browser.
- DuckDB sessions are read-only, with external access disabled and limits set.
- Never commit secrets. Never use real customer data, and nothing from the founder's employer.
- Only permissive licences (MIT, Apache 2.0, BSD). Check every new dependency and note its licence in the PR.

## How to work

- Before coding a feature, write a short plan (what, why, files, tests) and wait for approval.
- Keep changes small. Reference requirement IDs from the plan in commit messages, for example `feat(formula): FRM-2 ...`.
- Nothing is done without tests. Run lint, type checks and tests before saying a task is complete.
- If something is unclear or conflicts with the plan, ask instead of guessing.
- When a decision changes, update `docs/PROJECT_PLAN.md` and add an ADR.

## Stack

React, TypeScript, Vite, ECharts | FastAPI, Pydantic, SQLAlchemy + asyncpg | DuckDB, Parquet, Polars, SQLGlot, Lark | PostgreSQL, Valkey (not Redis, see ADR 0009) and Arq, Keycloak, LiteLLM | uv, pnpm, ruff, mypy, pytest, Vitest, Playwright

## Commands

To be filled in during M0 (`make dev`, `make test`, `make lint`).

## Dev machine

MacBook Pro with 16 GB. Keep Docker under 8 GB. Run the frontend and backend natively, and use Docker for Postgres, Valkey, Keycloak and LiteLLM.
