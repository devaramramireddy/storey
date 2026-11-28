"""OIDC access-token verification against Keycloak's JWKS (AUTH-1, AUTH-4)."""

import asyncio
import time
from collections.abc import Callable
from typing import Any

import httpx
import jwt
from pydantic import BaseModel, ValidationError

ALGORITHMS = ["RS256"]
LEEWAY_SECONDS = 30


class AuthError(Exception):
    """The token is missing, malformed, expired or not issued for us. Maps to 401."""


class IdpUnavailableError(Exception):
    """Keys could not be fetched and none are cached. Maps to 503."""


class TokenClaims(BaseModel):
    sub: str
    email: str | None = None
    name: str | None = None
    sid: str | None = None


class JwksCache:
    """Caches signing keys by kid. Serves stale keys when the IdP is unreachable."""

    def __init__(
        self,
        url: str,
        client: httpx.AsyncClient,
        ttl_seconds: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = url
        self._client = client
        self._ttl = ttl_seconds
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._lock = asyncio.Lock()

    def _fresh(self) -> bool:
        return self._fetched_at is not None and self._clock() - self._fetched_at < self._ttl

    async def _refresh(self) -> None:
        try:
            response = await self._client.get(self._url, timeout=5.0)
            response.raise_for_status()
            jwks = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWKSetError) as exc:
            if not self._keys:
                raise IdpUnavailableError("Identity provider unavailable") from exc
            return  # keep serving the stale keys
        self._keys = {k.key_id: k for k in jwks.keys if k.key_id}
        self._fetched_at = self._clock()

    async def get(self, kid: str) -> jwt.PyJWK:
        async with self._lock:
            if not self._fresh():
                await self._refresh()
            if kid not in self._keys:
                await self._refresh()  # key rotation: one refetch
            try:
                return self._keys[kid]
            except KeyError:
                raise AuthError("Unknown signing key") from None


class TokenVerifier:
    def __init__(self, jwks: JwksCache, *, issuer: str, audience: str) -> None:
        self._jwks = jwks
        self._issuer = issuer
        self._audience = audience

    async def verify(self, token: str) -> TokenClaims:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise AuthError("Malformed token") from exc
        if header.get("alg") not in ALGORITHMS:
            raise AuthError("Unsupported token algorithm")
        kid = header.get("kid")
        if not isinstance(kid, str):
            raise AuthError("Token has no key id")
        key = await self._jwks.get(kid)
        try:
            payload: dict[str, Any] = jwt.decode(
                token,
                key=key,
                algorithms=ALGORITHMS,
                audience=self._audience,
                issuer=self._issuer,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
            return TokenClaims.model_validate(payload)
        except (jwt.InvalidTokenError, ValidationError) as exc:
            raise AuthError("Invalid token") from exc
