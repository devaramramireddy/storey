"""Append-only audit log (AUTH-5). Rows are written in the caller's transaction,
so an action and its audit record commit or roll back together."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.context import current_context
from storey_api.models import AuditEvent, User


async def record(
    session: AsyncSession,
    action: str,
    *,
    actor: User | None,
    workspace_id: uuid.UUID | None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    ctx = current_context()
    session.add(
        AuditEvent(
            action=action,
            actor_user_id=actor.id if actor else None,
            workspace_id=workspace_id,
            target_type=target_type,
            target_id=target_id,
            request_id=ctx.request_id if ctx else None,
            ip=ctx.ip if ctx else None,
            user_agent=ctx.user_agent if ctx else None,
            details=metadata or {},
        )
    )
    await session.flush()
