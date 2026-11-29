"""Request dependencies: authentication and the current user."""

import uuid
from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Annotated, Any, Protocol

import httpx
import redis.asyncio
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.auth import AuthError, JwksCache, TokenClaims, TokenVerifier
from storey_api.config import get_settings
from storey_api.db import SessionDep
from storey_api.models import Membership, Role, User
from storey_api.storage import LocalStorage

bearer = HTTPBearer(auto_error=False)


class Verifier(Protocol):
    async def verify(self, token: str) -> TokenClaims: ...


@lru_cache
def get_verifier() -> Verifier:
    settings = get_settings()
    jwks = JwksCache(settings.oidc_jwks_url, httpx.AsyncClient())
    return TokenVerifier(jwks, issuer=settings.oidc_issuer, audience=settings.oidc_audience)


async def current_claims(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    verifier: Annotated[Verifier, Depends(get_verifier)],
) -> TokenClaims:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthError("Missing bearer token")
    claims = await verifier.verify(credentials.credentials)
    request.state.claims = claims
    return claims


async def upsert_user(session: AsyncSession, claims: TokenClaims) -> User:
    """Create the local user for this OIDC subject, or refresh its profile fields."""
    stmt = (
        insert(User)
        .values(oidc_sub=claims.sub, email=claims.email, display_name=claims.name)
        .on_conflict_do_update(
            index_elements=[User.oidc_sub],
            set_={"email": claims.email, "display_name": claims.name},
        )
        .returning(User)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(stmt)).one()


async def current_user(
    claims: Annotated[TokenClaims, Depends(current_claims)],
    session: SessionDep,
) -> User:
    return await upsert_user(session, claims)


class Valkey(Protocol):
    async def set(
        self, key: str, value: str, *, nx: bool = False, ex: int | None = None
    ) -> bool | None: ...

    async def incr(self, key: str) -> int: ...

    async def incrby(self, key: str, amount: int) -> int: ...

    async def get(self, key: str) -> bytes | str | None: ...

    async def expire(self, key: str, seconds: int) -> bool: ...


@lru_cache
def get_valkey() -> Valkey:
    client: Valkey = redis.asyncio.Redis.from_url(get_settings().valkey_url)
    return client


def require_role(*roles: Role) -> Callable[..., Awaitable[Membership]]:
    """Dependency for routes with a `workspace_id` path parameter (AUTH-2, AUTH-3).

    Non-members get 404 so workspace IDs cannot be probed; members without one
    of `roles` get 403. With no roles given, any member passes.
    """

    async def dependency(
        workspace_id: uuid.UUID,
        user: Annotated[User, Depends(current_user)],
        session: SessionDep,
    ) -> Membership:
        membership = await session.get(Membership, (user.id, workspace_id))
        if membership is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
        if roles and membership.role not in roles:
            raise HTTPException(status_code=403, detail="Your role does not allow this action")
        return membership

    return dependency


class Queue(Protocol):
    async def enqueue_job(self, function: str, *args: Any) -> Any: ...


_queue: Queue | None = None


async def get_queue() -> Queue:
    """Arq pool on Valkey, created on first use."""
    global _queue
    if _queue is None:
        from arq import create_pool
        from arq.connections import RedisSettings

        _queue = await create_pool(RedisSettings.from_dsn(get_settings().valkey_url))
    return _queue


@lru_cache
def get_storage() -> LocalStorage:
    return LocalStorage(get_settings().data_dir)
