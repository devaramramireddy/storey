# 0003. DuckDB on Parquet as the query engine

- Status: Accepted
- Date: 2026-11-29
- Requirements: ING-2, SEM-4, §8.1, §8.4

## Context
MVP data comes from files up to 200 MB, and widget queries on up to 10 million rows need answers in under a second. We want no warehouse to operate.

## Decision
Uploaded files are converted to immutable Parquet snapshots. Queries run on DuckDB in-process. Every session is read-only, with `enable_external_access=false`, `lock_configuration=true`, a memory limit and a per-query timeout. Only compiler-generated SELECT statements reach it. SQLGlot keeps the dialect swappable so warehouse adapters can come later.

## Consequences
- Fast analytics with no extra service.
- Concurrency is limited per process; scale out by running more API/worker processes reading shared object storage.
- Security depends on the session settings; they are tested, not assumed.
