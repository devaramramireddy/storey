"""Request dependencies: authentication and the current user."""

from functools import lru_cache
from typing import Annotated, Protocol

import httpx
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.auth import AuthError, JwksCache, TokenClaims, TokenVerifier
from storey_api.config import get_settings
from storey_api.db import get_session
from storey_api.models import User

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
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    return await upsert_user(session, claims)
