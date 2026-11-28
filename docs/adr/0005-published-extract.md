# 0005. Viewer and public chat reach only the published extract

- Status: Accepted
- Date: 2026-11-29
- Requirements: PUB-1..6, CHT-1, CHT-6, §6 principle 4

## Context
Public dashboards are exposed to anonymous users and an LLM. A mistake in access control on raw data would leak it.

## Decision
Publishing builds a frozen, pre-aggregated Parquet extract containing only what the widgets need plus the measures and dimensions the owner allows the chat to use, after the privacy check (PII/restricted columns removed or masked, k-anonymity suppression with k ≥ 5). Viewer and public widgets and chat query only this extract, served through a separate lightweight viewer path.

## Consequences
- Raw data is physically unreachable from viewer traffic.
- Viewer chat can only answer questions the extract supports; owners must republish to expand it.
- Extract builds add publish latency and storage.
