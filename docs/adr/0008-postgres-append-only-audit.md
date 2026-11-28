# 0008. PostgreSQL metadata with an append-only audit log

- Status: Accepted
- Date: 2026-11-29
- Requirements: AUTH-2, AUTH-5, §9.4

## Context
Metadata (users, workspaces, models, specs, publications) is relational. Compliance needs a tamper-resistant record of sensitive actions.

## Decision
PostgreSQL 16 stores metadata via SQLAlchemy 2 and Alembic. Every workspace-owned row carries `workspace_id`. `audit_event` is append-only: a database trigger rejects UPDATE and DELETE, and audit rows are written in the same transaction as the action they describe, so an action without its audit record cannot commit.

## Consequences
- Audit integrity does not depend on application code being correct.
- Retention and data-subject deletion of audit rows will need a controlled, privileged procedure (to be designed with the deletion flow).
