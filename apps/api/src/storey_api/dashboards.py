"""Dashboards: drafts with autosave revisions, and immutable versions (DSH-1, DSH-7, DSH-9)."""

import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update

from storey_api import audit
from storey_api.db import SessionDep
from storey_api.deps import current_user, require_role
from storey_api.models import Dashboard, DashboardVersion, Membership, Role, User
from storey_dashboard_spec.validate import empty_dashboard, validate

router = APIRouter()
Readers = Annotated[Membership, Depends(require_role(Role.OWNER, Role.EDITOR, Role.STEWARD))]
Editors = Annotated[Membership, Depends(require_role(Role.OWNER, Role.EDITOR))]
CurrentUser = Annotated[User, Depends(current_user)]


def _clean(value: str) -> str:
    value = " ".join(value.split())
    if not 1 <= len(value) <= 120:
        raise ValueError("Dashboard name must be between 1 and 120 characters")
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
        raise ValueError("Dashboard name cannot contain control or invalid characters")
    return value


class NameBody(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def clean(cls, v: str) -> str:
        return _clean(v)


class SpecBody(BaseModel):
    spec: dict[str, Any]
    revision: int = Field(ge=1)


class VersionBody(BaseModel):
    note: str = Field(default="", max_length=200)


class DashboardOut(BaseModel):
    id: uuid.UUID
    name: str
    spec: dict[str, Any]
    revision: int
    updated_at: datetime


class DashboardSummary(BaseModel):
    id: uuid.UUID
    name: str
    updated_at: datetime


class VersionOut(BaseModel):
    number: int
    note: str
    created_at: datetime


def _out(d: Dashboard) -> DashboardOut:
    return DashboardOut(
        id=d.id, name=d.name, spec=d.spec, revision=d.revision, updated_at=d.updated_at
    )


async def get_dashboard_row(
    session: SessionDep, workspace_id: uuid.UUID, dashboard_id: uuid.UUID
) -> Dashboard:
    d = await session.scalar(
        select(Dashboard).where(
            Dashboard.id == dashboard_id, Dashboard.workspace_id == workspace_id
        )
    )
    if d is None:
        raise HTTPException(404, "Dashboard not found")
    return d


@router.post("/workspaces/{workspace_id}/dashboards", status_code=201)
async def create_dashboard(
    body: NameBody, membership: Editors, user: CurrentUser, session: SessionDep
) -> DashboardOut:
    d = Dashboard(
        workspace_id=membership.workspace_id,
        name=body.name,
        spec=empty_dashboard(body.name),
        revision=1,
        created_by=user.id,
    )
    session.add(d)
    await session.flush()
    await audit.record(
        session,
        "dashboard.create",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dashboard",
        target_id=str(d.id),
        metadata={"name": d.name},
    )
    await session.refresh(d)
    return _out(d)


@router.get("/workspaces/{workspace_id}/dashboards")
async def list_dashboards(membership: Readers, session: SessionDep) -> list[DashboardSummary]:
    rows = await session.scalars(
        select(Dashboard)
        .where(Dashboard.workspace_id == membership.workspace_id)
        .order_by(func.lower(Dashboard.name))
    )
    return [DashboardSummary(id=d.id, name=d.name, updated_at=d.updated_at) for d in rows]


@router.get("/workspaces/{workspace_id}/dashboards/{dashboard_id}")
async def get_dashboard(
    dashboard_id: uuid.UUID, membership: Readers, session: SessionDep
) -> DashboardOut:
    return _out(await get_dashboard_row(session, membership.workspace_id, dashboard_id))


@router.patch("/workspaces/{workspace_id}/dashboards/{dashboard_id}")
async def rename_dashboard(
    dashboard_id: uuid.UUID,
    body: NameBody,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> DashboardOut:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    before = d.name
    d.name = body.name
    await audit.record(
        session,
        "dashboard.rename",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dashboard",
        target_id=str(d.id),
        metadata={"from": before, "to": d.name},
    )
    await session.flush()
    await session.refresh(d)
    return _out(d)


@router.delete("/workspaces/{workspace_id}/dashboards/{dashboard_id}", status_code=204)
async def delete_dashboard(
    dashboard_id: uuid.UUID, membership: Editors, user: CurrentUser, session: SessionDep
) -> None:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    await session.delete(d)
    await audit.record(
        session,
        "dashboard.delete",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dashboard",
        target_id=str(d.id),
        metadata={"name": d.name},
    )


@router.put("/workspaces/{workspace_id}/dashboards/{dashboard_id}/spec")
async def save_spec(
    dashboard_id: uuid.UUID, body: SpecBody, membership: Editors, session: SessionDep
) -> DashboardOut:
    """Autosave (DSH-7). Widgets whose fields no longer exist are allowed; they show an error."""
    if errors := validate(body.spec):
        raise HTTPException(422, "; ".join(errors))
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    result = await session.execute(
        update(Dashboard)
        .where(Dashboard.id == d.id, Dashboard.revision == body.revision)
        .values(spec=body.spec, revision=Dashboard.revision + 1, updated_at=func.now())
        .returning(Dashboard.revision)
    )
    if result.scalar_one_or_none() is None:
        await session.refresh(d)
        raise HTTPException(
            409,
            {
                "message": "This dashboard was changed elsewhere. "
                "Reload to see the latest version.",
                "revision": d.revision,
            },
        )
    await session.refresh(d)
    return _out(d)


async def _next_version(session: SessionDep, dashboard_id: uuid.UUID) -> int:
    current = await session.scalar(
        select(func.max(DashboardVersion.number)).where(
            DashboardVersion.dashboard_id == dashboard_id
        )
    )
    return int(current or 0) + 1


@router.post("/workspaces/{workspace_id}/dashboards/{dashboard_id}/versions", status_code=201)
async def create_version(
    dashboard_id: uuid.UUID,
    body: VersionBody,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> VersionOut:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    v = DashboardVersion(
        dashboard_id=d.id,
        number=await _next_version(session, d.id),
        spec=d.spec,
        note=body.note.strip(),
        created_by=user.id,
    )
    session.add(v)
    await session.flush()
    await audit.record(
        session,
        "dashboard.version.create",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dashboard",
        target_id=str(d.id),
        metadata={"number": v.number},
    )
    await session.refresh(v)
    return VersionOut(number=v.number, note=v.note, created_at=v.created_at)


@router.get("/workspaces/{workspace_id}/dashboards/{dashboard_id}/versions")
async def list_versions(
    dashboard_id: uuid.UUID, membership: Readers, session: SessionDep
) -> list[VersionOut]:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    rows = await session.scalars(
        select(DashboardVersion)
        .where(DashboardVersion.dashboard_id == d.id)
        .order_by(DashboardVersion.number.desc())
    )
    return [VersionOut(number=v.number, note=v.note, created_at=v.created_at) for v in rows]


@router.post("/workspaces/{workspace_id}/dashboards/{dashboard_id}/versions/{number}/restore")
async def restore_version(
    dashboard_id: uuid.UUID,
    number: int,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> DashboardOut:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    v = await session.scalar(
        select(DashboardVersion).where(
            DashboardVersion.dashboard_id == d.id, DashboardVersion.number == number
        )
    )
    if v is None:
        raise HTTPException(404, "Version not found")
    d.spec = v.spec
    d.revision += 1
    session.add(
        DashboardVersion(
            dashboard_id=d.id,
            number=await _next_version(session, d.id),
            spec=v.spec,
            note=f"Restored from version {number}",
            created_by=user.id,
        )
    )
    await audit.record(
        session,
        "dashboard.version.restore",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dashboard",
        target_id=str(d.id),
        metadata={"number": number},
    )
    await session.flush()
    await session.refresh(d)
    return _out(d)
