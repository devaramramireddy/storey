# 0012. Local file storage behind a Storage interface

- Status: Accepted
- Date: 2026-11-29
- Requirements: ING-2, ING-8, PUB-1, §8.2 (data residency)

## Context
Uploads, Parquet snapshots and published extracts need durable file storage. Production will use S3-compatible object storage in a UAE region; private deployments will use whatever the customer runs. The obvious dev choice, MinIO, is AGPL-3.0 and so cannot be part of anything we distribute (ADR 0011).

## Decision
- A small `Storage` interface in the API owns all paths. Paths are built only from server-generated UUIDs (`uploads/{workspace}/{upload}/source.{ext}`, `snapshots/{workspace}/{dataset}/{snapshot}.parquet`), never from user file names.
- M1 ships `LocalStorage` rooted at `STOREY_DATA_DIR` (default `./var/data`, git-ignored). Writes are atomic: temp file, then rename.
- An S3-compatible adapter comes when the first hosted environment is set up. Permissive candidates: cloud S3 directly, or SeaweedFS (Apache-2.0) for self-hosting.

## Consequences
- Dev needs no extra container and stays inside the Docker memory budget.
- API and worker must share the data directory (true in dev; in containers, mount one volume).
- DuckDB and Polars read local Parquet directly; the S3 adapter will need DuckDB's httpfs or presigned paths, which must stay compatible with read-only, no-external-access sessions (ADR 0003).
