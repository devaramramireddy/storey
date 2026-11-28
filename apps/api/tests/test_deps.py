from collections.abc import AsyncIterator
from typing import Annotated

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from storey_api.auth import AuthError, IdpUnavailableError, TokenClaims
from storey_api.db import get_session
from storey_api.deps import current_user, get_verifier
from storey_api.errors import install_error_handlers
from storey_api.models import User


class StubVerifier:
    def __init__(self) -> None:
        self.claims: TokenClaims | None = TokenClaims(
            sub="sub-1", email="a@example.com", name="Alice", sid="s1"
        )
        self.error: Exception | None = None

    async def verify(self, token: str) -> TokenClaims:
        if self.error:
            raise self.error
        assert token == "good-token"
        assert self.claims is not None
        return self.claims


@pytest.fixture
def verifier() -> StubVerifier:
    return StubVerifier()


@pytest.fixture
def client(
    sessionmaker: async_sessionmaker[AsyncSession], verifier: StubVerifier
) -> httpx.AsyncClient:
    app = FastAPI()
    install_error_handlers(app)

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as s, s.begin():
            yield s

    @app.get("/whoami")
    async def whoami(user: Annotated[User, Depends(current_user)]) -> dict[str, str | None]:
        return {"id": str(user.id), "email": user.email}

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_verifier] = lambda: verifier
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


AUTH = {"Authorization": "Bearer good-token"}


async def test_first_request_creates_user(client: httpx.AsyncClient, session: AsyncSession) -> None:
    response = await client.get("/whoami", headers=AUTH)
    assert response.status_code == 200
    users = (await session.scalars(select(User).where(User.oidc_sub == "sub-1"))).all()
    assert len(users) == 1
    assert str(users[0].id) == response.json()["id"]


async def test_profile_changes_update_same_user(
    client: httpx.AsyncClient, verifier: StubVerifier
) -> None:
    first = (await client.get("/whoami", headers=AUTH)).json()
    verifier.claims = TokenClaims(sub="sub-1", email="new@example.com", name="Alice", sid="s1")
    second = (await client.get("/whoami", headers=AUTH)).json()
    assert second["id"] == first["id"]
    assert second["email"] == "new@example.com"


async def test_missing_token_is_401(client: httpx.AsyncClient) -> None:
    response = await client.get("/whoami")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_invalid_token_is_401(client: httpx.AsyncClient, verifier: StubVerifier) -> None:
    verifier.error = AuthError("Invalid token")
    response = await client.get("/whoami", headers=AUTH)
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


async def test_idp_down_is_503(client: httpx.AsyncClient, verifier: StubVerifier) -> None:
    verifier.error = IdpUnavailableError("down")
    response = await client.get("/whoami", headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "Identity provider unavailable"}
