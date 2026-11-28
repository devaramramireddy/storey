import uuid
from typing import Any

import httpx
import pytest
from api_support import FakeValkey, auth
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api import audit
from storey_api.models import AuditEvent, Workspace


async def test_audit_failure_rolls_back_the_action(
    client: httpx.AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("audit store down")

    monkeypatch.setattr(audit, "record", broken)
    response = await client.post("/workspaces", json={"name": "Acme"}, headers=auth())
    assert response.status_code == 500
    assert "audit store down" not in response.text
    assert await session.scalar(select(func.count()).select_from(Workspace)) == 0


async def test_login_recorded_once_per_session(
    client: httpx.AsyncClient, session: AsyncSession, valkey: FakeValkey
) -> None:
    await client.get("/me", headers=auth())
    await client.get("/me", headers=auth())
    logins = (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "user.login"))
    ).all()
    assert len(logins) == 1
    assert logins[0].details == {"sid": "sa"}
    assert valkey.data["login:sa"][1] == 12 * 60 * 60


async def test_request_id_echoed_and_stored(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    rid = str(uuid.uuid4())
    response = await client.post(
        "/workspaces", json={"name": "Acme"}, headers=auth(**{"X-Request-ID": rid})
    )
    assert response.headers["X-Request-ID"] == rid
    event = (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "workspace.create"))
    ).one()
    assert str(event.request_id) == rid
    assert event.ip is not None
    assert event.user_agent is not None


async def test_invalid_request_id_replaced(client: httpx.AsyncClient) -> None:
    response = await client.get("/healthz", headers={"X-Request-ID": "<script>"})
    generated = response.headers["X-Request-ID"]
    assert generated != "<script>"
    uuid.UUID(generated)


async def test_login_still_recorded_when_valkey_down(
    client: httpx.AsyncClient, session: AsyncSession, valkey: FakeValkey
) -> None:
    async def down(*args: Any, **kwargs: Any) -> None:
        raise ConnectionError("valkey down")

    valkey.set = down  # type: ignore[method-assign]
    response = await client.get("/me", headers=auth())
    assert response.status_code == 200
    logins = await session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "user.login")
    )
    assert logins == 1


async def test_token_without_sid_records_no_login(
    client: httpx.AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    import api_support

    from storey_api.auth import TokenClaims

    monkeypatch.setitem(
        api_support.USERS, "token-nosid", TokenClaims(sub="carol", email=None, name=None)
    )
    response = await client.get("/me", headers=auth("token-nosid"))
    assert response.status_code == 200
    logins = await session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "user.login")
    )
    assert logins == 0


async def test_commit_failure_is_500_not_201(
    app: Any, client: httpx.AsyncClient, sessionmaker: Any
) -> None:
    """The commit must finish before the response status is sent."""
    from collections.abc import AsyncIterator

    from storey_api.db import get_session

    async def failing_commit() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as s:
            yield s
            raise ConnectionError("connection lost during COMMIT")

    app.dependency_overrides[get_session] = failing_commit
    response = await client.post("/workspaces", json={"name": "Acme"}, headers=auth())
    assert response.status_code == 500
