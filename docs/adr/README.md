# Architecture Decision Records

Significant or hard-to-reverse decisions. One file per decision, numbered, never deleted. A superseded ADR gets status `Superseded by NNNN`.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-monorepo-uv-pnpm.md) | Monorepo with uv and pnpm workspaces | Accepted |
| [0002](0002-semantic-layer-single-path.md) | The semantic layer is the only path to data | Accepted |
| [0003](0003-duckdb-parquet-engine.md) | DuckDB on Parquet as the query engine | Accepted |
| [0004](0004-formula-lark-sqlglot.md) | Formulas compile through Lark and SQLGlot | Accepted |
| [0005](0005-published-extract.md) | Viewer and public chat reach only the published extract | Accepted |
| [0006](0006-litellm-gateway-routing.md) | LiteLLM gateway with routing by data classification | Accepted |
| [0007](0007-keycloak-oidc.md) | Keycloak for OIDC identity | Accepted |
| [0008](0008-postgres-append-only-audit.md) | PostgreSQL metadata with an append-only audit log | Accepted |
| [0009](0009-valkey-asyncpg-licensing.md) | Valkey instead of Redis, asyncpg instead of psycopg | Accepted |
| [0010](0010-own-agent-loop.md) | Our own small tool-calling agent loop | Accepted |
| [0011](0011-licence-policy-scope-and-exceptions.md) | Licence policy: scope and reviewed exceptions | Accepted |
| [0012](0012-file-storage.md) | Local file storage behind a Storage interface | Accepted |
| [0013](0013-upload-scanning.md) | Pluggable upload scanning with built-in safety checks | Accepted |
| [0014](0014-pii-detection-rules.md) | Rule-based PII detection for tabular columns | Accepted |
| [0015](0015-classification-invariants.md) | Classification rules that publishing relies on | Accepted |
| [0016](0016-published-extracts.md) | Published extracts are precomputed widget results per filter choice | Accepted |
| [0017](0017-published-chat-uses-frozen-widget-series.md) | Published chat uses frozen widget series | Accepted |

## Template

```markdown
# NNNN. Title

- Status: Proposed | Accepted | Superseded by NNNN
- Date: YYYY-MM-DD
- Requirements: IDs from docs/PROJECT_PLAN.md

## Context
## Decision
## Consequences
```
