# 0017. Published chat uses frozen widget series

- Status: Accepted
- Date: 2026-11-29
- Requirements: CHT-1, CHT-3, CHT-5, CHT-7, PUB-1, PUB-4

## Context

ADR 0016 freezes every widget result for each published filter choice. M2 needs a queryable public-chat scope without allowing viewer traffic to open raw snapshots, load the workspace model or run DuckDB. Building a second general-purpose cube would duplicate privacy logic and make non-additive measures and secondary suppression difficult to reason about.

## Decision

Each publication extract includes a chat catalogue of the aggregate widget series already frozen for the viewer. A catalogue entry has an opaque source ID, display label, measures, dimensions and approved filter-choice keys. It carries no dataset ID, snapshot path, formula or SQL.

Published `describe_model` lists the catalogue. `query_metric` can retrieve an exact frozen series and filter choice. It cannot create new groupings, combine filters, reaggregate rows or access hidden results. `render_chart` uses the same frozen series. Formula preview is unavailable in published scope, and verified-example search returns no results until M3.

Builder chat continues to use structured semantic queries through `packages/semantic`.

## Consequences

- Public chat has the same disclosure boundary and suppression behavior as the visible dashboard.
- Every public answer can cite the exact widget series and filter choice used.
- Public chat can answer only questions supported by published widgets. The owner must add a widget and republish to expand the scope.
- The extract stores a small catalogue while result rows remain single-copy.
