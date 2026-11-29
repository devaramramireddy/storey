# Storey

Storey turns uploaded data into publishable dashboards with a governed data assistant. The first vertical is real estate.

Read [the project plan](docs/PROJECT_PLAN.md) for requirements and milestone status. Consult the [architecture decisions](docs/adr/README.md) and [threat model](docs/threat-model.md) for the area you change.

## Project constraints

- Put privacy, compliance, data sovereignty and responsible AI first. Use synthetic sample data and keep secrets and employer material out of the repository.
- Route dashboard, formula and assistant queries through `packages/semantic`. Keep formulas in the Lark and SQLGlot pipeline. Keep DuckDB sessions read-only, with external access disabled and resource limits applied.
- Keep row-level data out of model inputs unless the dataset explicitly permits it. Published and invited viewers, including their assistant, can use only the approved published extract. Preserve the review and suppression rules in ADRs 0015 and 0016.
- Preserve workspace scoping, API role checks, and append-only audit logging for sensitive actions.
- Follow the shipped dependency licence policy in ADR 0011 and run `make licences` when dependencies change.

## Development

- Start features with a short plan covering the reason, affected files and tests. Keep changes small and reference project requirement IDs in commit messages. Record significant decisions in an ADR and update the project plan when they change.
- Run `make install` to set up Python and JavaScript workspaces, or use the existing locked environments. Run `make dev` for native app processes and Docker infrastructure. Keep Docker within the 8 GB local budget.
- Run `make lint`, `make typecheck` and `make test` before completing a change. Python integration tests need `make infra-up`. For browser flows, run `make infra-up && make migrate` followed by `make e2e`. Build the web app with `pnpm --filter @storey/web build`.
