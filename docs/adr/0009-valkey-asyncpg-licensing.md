# 0009. Valkey instead of Redis, asyncpg instead of psycopg

- Status: Accepted
- Date: 2026-11-29
- Requirements: §6 principle 7, §9.2

## Context
The plan named Redis and SQLAlchemy without a driver. Redis 7.4+ is licensed RSALv2/SSPLv1, and Redis 8 adds AGPLv3 as an option; none are permissive. psycopg 3, the usual Postgres driver, is LGPL-3.0. Our policy allows only MIT, Apache 2.0 and BSD in anything we distribute, including private deployments.

## Decision
- Use **Valkey** (BSD-3-Clause), the Linux Foundation fork of Redis 7.2, for queues, rate limits and cache. Arq and redis-py (MIT) work with it unchanged.
- Use **asyncpg** (Apache 2.0) as the PostgreSQL driver for SQLAlchemy and Alembic.

## Consequences
- No licence exposure in private deployments.
- Redis-only features added after 7.2 are unavailable; we do not need them.
- Synchronous scripts must use SQLAlchemy's async engine or run inside an event loop.
