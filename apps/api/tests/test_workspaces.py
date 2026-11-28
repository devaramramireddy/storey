from typing import Annotated, Any

import httpx
import pytest
from api_support import auth
from fastapi import Depends, FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.deps import require_role
from storey_api.models import AuditEvent, Membership, Role, User, Workspace


async def create(client: httpx.AsyncClient, name: str, token: str = "token-alice") -> Any:
    return await client.post("/workspaces", json={"name": name}, headers=auth(token))


async def test_create_workspace_makes_caller_owner(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    response = await create(client, "Acme Realty")
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Acme Realty"
    assert body["role"] == "owner"
    events = (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "workspace.create"))
    ).all()
    assert len(events) == 1
    assert str(events[0].workspace_id) == body["id"]
    assert events[0].target_type == "workspace"


async def test_get_workspace_as_member(client: httpx.AsyncClient) -> None:
    ws = (await create(client, "Acme Realty")).json()
    response = await client.get(f"/workspaces/{ws['id']}", headers=auth())
    assert response.status_code == 200
    assert response.json() == {"id": ws["id"], "name": "Acme Realty", "role": "owner"}


async def test_other_users_workspace_is_404(client: httpx.AsyncClient) -> None:
    ws = (await create(client, "Acme Realty")).json()
    response = await client.get(f"/workspaces/{ws['id']}", headers=auth("token-bob"))
    assert response.status_code == 404
    assert response.json() == {"detail": "Workspace not found"}


async def test_nonexistent_workspace_is_404(client: httpx.AsyncClient) -> None:
    response = await client.get("/workspaces/01900000-0000-7000-8000-000000000000", headers=auth())
    assert response.status_code == 404


async def test_malformed_workspace_id_is_422(client: httpx.AsyncClient) -> None:
    response = await client.get("/workspaces/not-a-uuid", headers=auth())
    assert response.status_code == 422


async def test_role_check_forbids_member_without_role(
    app: FastAPI, client: httpx.AsyncClient, session: AsyncSession
) -> None:
    @app.get("/workspaces/{workspace_id}/owner-only")
    async def owner_only(
        m: Annotated[Membership, Depends(require_role(Role.OWNER))],
    ) -> dict[str, str]:
        return {"ok": "yes"}

    ws = (await create(client, "Acme Realty")).json()
    await client.get("/me", headers=auth("token-bob"))  # creates Bob
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=ws["id"], role=Role.VIEWER))
    await session.flush()

    assert (
        await client.get(f"/workspaces/{ws['id']}/owner-only", headers=auth())
    ).status_code == 200
    forbidden = await client.get(f"/workspaces/{ws['id']}/owner-only", headers=auth("token-bob"))
    assert forbidden.status_code == 403


@pytest.mark.parametrize(
    "name",
    ["", "   ", "x" * 81, "a\x00b", "line\nbreak"],
    ids=["empty", "whitespace", "too-long", "nul", "newline"],
)
async def test_invalid_names_rejected(client: httpx.AsyncClient, name: str) -> None:
    response = await create(client, name)
    assert response.status_code == 422
    assert "Workspace name" in response.text


async def test_lone_surrogate_name_is_422_not_500(client: httpx.AsyncClient) -> None:
    # Valid JSON (escaped), but not encodable as UTF-8 for the database.
    response = await client.post(
        "/workspaces",
        content=b'{"name": "ab\\ud800cd"}',
        headers=auth(**{"Content-Type": "application/json"}),
    )
    assert response.status_code == 422
    assert "Workspace name" in response.text


async def test_missing_name_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post("/workspaces", json={}, headers=auth())
    assert response.status_code == 422


async def test_name_is_trimmed_and_unicode_allowed(client: httpx.AsyncClient) -> None:
    response = await create(client, "  مكتب دبي  ")
    assert response.status_code == 201
    assert response.json()["name"] == "مكتب دبي"


async def test_name_of_exactly_80_chars_allowed(client: httpx.AsyncClient) -> None:
    assert (await create(client, "x" * 80)).status_code == 201


async def test_me_lists_only_own_workspaces(client: httpx.AsyncClient) -> None:
    await create(client, "Beta Homes")
    await create(client, "Acme Realty")
    await create(client, "Bob Brokers", token="token-bob")
    response = await client.get("/me", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["display_name"] == "Alice"
    assert [w["name"] for w in body["workspaces"]] == ["Acme Realty", "Beta Homes"]
    assert {w["role"] for w in body["workspaces"]} == {"owner"}


async def test_me_without_workspaces(client: httpx.AsyncClient) -> None:
    body = (await client.get("/me", headers=auth("token-bob"))).json()
    assert body["workspaces"] == []


async def test_endpoints_require_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get("/me")).status_code == 401
    assert (await client.post("/workspaces", json={"name": "x"})).status_code == 401
    assert (await client.get("/me", headers=auth("token-mallory"))).status_code == 401


async def test_workspace_count_unchanged_by_rejected_create(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    await create(client, "")
    assert await session.scalar(select(func.count()).select_from(Workspace)) == 0
