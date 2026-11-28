# 0001. Monorepo with uv and pnpm workspaces

- Status: Accepted
- Date: 2026-11-29
- Requirements: M0

## Context
Storey has a Python backend (API, worker, semantic, formula, agent, privacy packages) and a TypeScript frontend that share contracts such as the Dashboard Spec. One developer works on it, and changes often cut across both sides.

## Decision
One repository. Python projects form a uv workspace declared in the root `pyproject.toml` with members under `apps/` and `packages/`. JavaScript projects form a pnpm workspace. A root `Makefile` is the single entry point (`make dev`, `make test`, `make lint`). Shared packages are added only in the milestone that first needs them.

## Consequences
- Atomic commits across frontend, backend and schema.
- One lockfile per ecosystem (`uv.lock`, `pnpm-lock.yaml`), so builds are reproducible.
- CI must be path-aware later if build times grow.
