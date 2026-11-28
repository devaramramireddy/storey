"""Current user and workspace endpoints (AUTH-2, AUTH-3, AUTH-5)."""

import logging
import unicodedata
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api import audit
from storey_api.auth import TokenClaims
from storey_api.db import get_session
from storey_api.deps import Valkey, current_claims, current_user, get_valkey, require_role
from storey_api.models import Membership, Role, User, Workspace

log = logging.getLogger(__name__)
router = APIRouter()

NAME_MAX = 80
LOGIN_DEDUP_SECONDS = 12 * 60 * 60


class WorkspaceCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= NAME_MAX:
            raise ValueError(f"Workspace name must be between 1 and {NAME_MAX} characters")
        if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
            # Cc: control characters and line breaks. Cs: lone surrogates (valid JSON
            # escapes, but not encodable as UTF-8, so the database would reject them).
            raise ValueError("Workspace name cannot contain control or invalid characters")
        return value


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role


class UserOut(BaseModel):
    id: uuid.UUID
    email: str | None
    display_name: str | None


class MeOut(BaseModel):
    user: UserOut
    workspaces: list[WorkspaceOut]


async def _record_login_once(
    session: AsyncSession, valkey: Valkey, user: User, claims: TokenClaims
) -> None:
    if not claims.sid:
        return
    try:
        first = await valkey.set(f"login:{claims.sid}", "1", nx=True, ex=LOGIN_DEDUP_SECONDS)
    except Exception:  # Valkey down: over-record rather than lose a login event
        log.warning("valkey unavailable for login dedup", exc_info=True)
        first = True
    if first:
        await audit.record(
            session, "user.login", actor=user, workspace_id=None, metadata={"sid": claims.sid}
        )


@router.get("/me")
async def me(
    user: Annotated[User, Depends(current_user)],
    claims: Annotated[TokenClaims, Depends(current_claims)],
    session: Annotated[AsyncSession, Depends(get_session)],
    valkey: Annotated[Valkey, Depends(get_valkey)],
) -> MeOut:
    await _record_login_once(session, valkey, user, claims)
    rows = await session.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.name, Workspace.id)
    )
    return MeOut(
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name),
        workspaces=[WorkspaceOut(id=ws.id, name=ws.name, role=role) for ws, role in rows],
    )


@router.post("/workspaces", status_code=201)
async def create_workspace(
    body: WorkspaceCreate,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> WorkspaceOut:
    workspace = Workspace(name=body.name, created_by=user.id)
    session.add(workspace)
    await session.flush()
    session.add(Membership(user_id=user.id, workspace_id=workspace.id, role=Role.OWNER))
    await audit.record(
        session,
        "workspace.create",
        actor=user,
        workspace_id=workspace.id,
        target_type="workspace",
        target_id=str(workspace.id),
    )
    return WorkspaceOut(id=workspace.id, name=workspace.name, role=Role.OWNER)


@router.get("/workspaces/{workspace_id}")
async def get_workspace(
    membership: Annotated[Membership, Depends(require_role())],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> WorkspaceOut:
    workspace = await session.get_one(Workspace, membership.workspace_id)
    return WorkspaceOut(id=workspace.id, name=workspace.name, role=membership.role)
