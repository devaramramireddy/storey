import copy
from typing import Any

import httpx
import pytest
from api_support import auth
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import AuditEvent, Membership, Role, User


@pytest.fixture
async def ws(client: httpx.AsyncClient) -> str:
    return str(
        (await client.post("/workspaces", json={"name": "Acme"}, headers=auth())).json()["id"]
    )


async def create(
    client: httpx.AsyncClient, ws: str, name: str = "Sales overview"
) -> dict[str, Any]:
    response = await client.post(
        f"/workspaces/{ws}/dashboards", json={"name": name}, headers=auth()
    )
    assert response.status_code == 201
    return dict(response.json())


async def test_create_list_get_rename_delete(
    client: httpx.AsyncClient, ws: str, session: AsyncSession
) -> None:
    created = await create(client, ws)
    assert created["revision"] == 1
    assert created["spec"]["title"] == "Sales overview"
    assert len(created["spec"]["pages"]) == 1
    listed = (await client.get(f"/workspaces/{ws}/dashboards", headers=auth())).json()
    assert [d["name"] for d in listed] == ["Sales overview"]
    got = (await client.get(f"/workspaces/{ws}/dashboards/{created['id']}", headers=auth())).json()
    assert got["spec"] == created["spec"]
    renamed = await client.patch(
        f"/workspaces/{ws}/dashboards/{created['id']}", json={"name": "Q1"}, headers=auth()
    )
    assert renamed.json()["name"] == "Q1"
    assert (
        await client.delete(f"/workspaces/{ws}/dashboards/{created['id']}", headers=auth())
    ).status_code == 204
    assert (
        await client.get(f"/workspaces/{ws}/dashboards/{created['id']}", headers=auth())
    ).status_code == 404
    actions = set(
        (
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.action.like("dashboard.%"))
            )
        ).all()
    )
    assert {"dashboard.create", "dashboard.rename", "dashboard.delete"} <= actions


async def save(
    client: httpx.AsyncClient, ws: str, d: dict[str, Any], spec: dict[str, Any], revision: int
) -> httpx.Response:
    return await client.put(
        f"/workspaces/{ws}/dashboards/{d['id']}/spec",
        json={"spec": spec, "revision": revision},
        headers=auth(),
    )


async def test_autosave_uses_revisions(client: httpx.AsyncClient, ws: str) -> None:
    d = await create(client, ws)
    spec = copy.deepcopy(d["spec"])
    spec["title"] = "Changed"
    first = await save(client, ws, d, spec, 1)
    assert first.status_code == 200
    assert first.json()["revision"] == 2
    stale = await save(client, ws, d, spec, 1)  # another tab still on revision 1
    assert stale.status_code == 409
    assert stale.json()["detail"]["revision"] == 2
    got = (await client.get(f"/workspaces/{ws}/dashboards/{d['id']}", headers=auth())).json()
    assert got["spec"]["title"] == "Changed"


async def test_invalid_spec_is_422_with_messages(client: httpx.AsyncClient, ws: str) -> None:
    d = await create(client, ws)
    spec = copy.deepcopy(d["spec"])
    spec["pages"][0]["widgets"].append(
        {"id": "x", "type": "text", "markdown": "hi", "script": "alert(1)"}
    )
    response = await save(client, ws, d, spec, 1)
    assert response.status_code == 422
    assert "script" in response.text


async def test_versions_and_restore(
    client: httpx.AsyncClient, ws: str, session: AsyncSession
) -> None:
    d = await create(client, ws)
    v1 = await client.post(
        f"/workspaces/{ws}/dashboards/{d['id']}/versions", json={"note": "first"}, headers=auth()
    )
    assert v1.status_code == 201
    assert v1.json()["number"] == 1
    spec = copy.deepcopy(d["spec"])
    spec["title"] = "Second"
    await save(client, ws, d, spec, 1)
    versions = (
        await client.get(f"/workspaces/{ws}/dashboards/{d['id']}/versions", headers=auth())
    ).json()
    assert [(v["number"], v["note"]) for v in versions] == [(1, "first")]
    assert "spec" not in versions[0]
    restored = await client.post(
        f"/workspaces/{ws}/dashboards/{d['id']}/versions/1/restore", headers=auth()
    )
    assert restored.status_code == 200
    assert restored.json()["spec"]["title"] == "Sales overview"
    assert restored.json()["revision"] == 3
    versions = (
        await client.get(f"/workspaces/{ws}/dashboards/{d['id']}/versions", headers=auth())
    ).json()
    assert [(v["number"], v["note"]) for v in versions] == [
        (2, "Restored from version 1"),
        (1, "first"),
    ]
    with pytest.raises(DBAPIError, match="immutable"):
        async with session.begin_nested():
            await session.execute(text("UPDATE dashboard_version SET note = 'x'"))
    actions = set(
        (
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.action.like("dashboard.version%"))
            )
        ).all()
    )
    assert actions == {"dashboard.version.create", "dashboard.version.restore"}


async def test_restoring_a_missing_version_is_404(client: httpx.AsyncClient, ws: str) -> None:
    d = await create(client, ws)
    response = await client.post(
        f"/workspaces/{ws}/dashboards/{d['id']}/versions/9/restore", headers=auth()
    )
    assert response.status_code == 404


async def add_member(client: httpx.AsyncClient, session: AsyncSession, ws: str, role: Role) -> None:
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=ws, role=role))
    await session.flush()


async def test_viewer_has_no_builder_access(
    client: httpx.AsyncClient, ws: str, session: AsyncSession
) -> None:
    d = await create(client, ws)
    await add_member(client, session, ws, Role.VIEWER)
    assert (
        await client.get(f"/workspaces/{ws}/dashboards/{d['id']}", headers=auth("token-bob"))
    ).status_code == 403


async def test_steward_reads_but_cannot_edit(
    client: httpx.AsyncClient, ws: str, session: AsyncSession
) -> None:
    d = await create(client, ws)
    await add_member(client, session, ws, Role.STEWARD)
    assert (
        await client.get(f"/workspaces/{ws}/dashboards/{d['id']}", headers=auth("token-bob"))
    ).status_code == 200
    response = await client.put(
        f"/workspaces/{ws}/dashboards/{d['id']}/spec",
        json={"spec": d["spec"], "revision": 1},
        headers=auth("token-bob"),
    )
    assert response.status_code == 403


async def test_other_workspace_is_404(client: httpx.AsyncClient, ws: str) -> None:
    d = await create(client, ws)
    other = (
        await client.post("/workspaces", json={"name": "B"}, headers=auth("token-bob"))
    ).json()["id"]
    assert (
        await client.get(f"/workspaces/{other}/dashboards/{d['id']}", headers=auth("token-bob"))
    ).status_code == 404


async def test_names_are_validated(client: httpx.AsyncClient, ws: str) -> None:
    response = await client.post(
        f"/workspaces/{ws}/dashboards", json={"name": "  "}, headers=auth()
    )
    assert response.status_code == 422
