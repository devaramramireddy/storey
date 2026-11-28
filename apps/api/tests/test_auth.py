import time
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from storey_api.auth import AuthError, IdpUnavailableError, JwksCache, TokenVerifier

ISSUER = "http://idp.test/realms/storey"
AUDIENCE = "storey-api"
JWKS_URL = f"{ISSUER}/protocol/openid-connect/certs"


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def make_key(kid: str) -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return key, jwk


KEY, JWK = make_key("k1")
OTHER_KEY, OTHER_JWK = make_key("k2")


def claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    base = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "user-123",
        "email": "alice@example.com",
        "name": "Alice Example",
        "sid": "session-1",
        "iat": now,
        "nbf": now,
        "exp": now + 300,
    }
    base.update(overrides)
    return base


def sign(payload: dict[str, Any], key: rsa.RSAPrivateKey = KEY, kid: str = "k1") -> str:
    return jwt.encode(payload, key, algorithm="RS256", headers={"kid": kid})


class FakeIdp:
    """Serves a JWKS document; can be switched off to simulate an outage."""

    def __init__(self, keys: list[dict[str, Any]]) -> None:
        self.keys = keys
        self.up = True
        self.calls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if not self.up:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json={"keys": self.keys})


def make_verifier(idp: FakeIdp, clock: Clock | None = None) -> TokenVerifier:
    client = httpx.AsyncClient(transport=httpx.MockTransport(idp.handler))
    cache = JwksCache(JWKS_URL, client, ttl_seconds=600, clock=clock or Clock())
    return TokenVerifier(cache, issuer=ISSUER, audience=AUDIENCE)


async def test_valid_token_returns_claims() -> None:
    result = await make_verifier(FakeIdp([JWK])).verify(sign(claims()))
    assert result.sub == "user-123"
    assert result.email == "alice@example.com"
    assert result.name == "Alice Example"
    assert result.sid == "session-1"


@pytest.mark.parametrize(
    "token_factory",
    [
        pytest.param(lambda: sign(claims(exp=int(time.time()) - 120)), id="expired"),
        pytest.param(lambda: sign(claims(iss="http://evil.test/realms/storey")), id="wrong-iss"),
        pytest.param(lambda: sign(claims(aud="other-api")), id="wrong-aud"),
        pytest.param(lambda: sign(claims(), key=OTHER_KEY, kid="k1"), id="bad-signature"),
        pytest.param(
            lambda: jwt.encode(claims(), "", algorithm="none", headers={"kid": "k1"}),
            id="alg-none",
        ),
        pytest.param(
            lambda: jwt.encode(claims(), "x" * 32, algorithm="HS256", headers={"kid": "k1"}),
            id="hs256",
        ),
        pytest.param(lambda: "not-a-jwt", id="garbage"),
        pytest.param(lambda: sign({k: v for k, v in claims().items() if k != "sub"}), id="no-sub"),
    ],
)
async def test_invalid_tokens_raise_auth_error(token_factory: Any) -> None:
    with pytest.raises(AuthError):
        await make_verifier(FakeIdp([JWK])).verify(token_factory())


async def test_idp_down_without_cache_raises_unavailable() -> None:
    idp = FakeIdp([JWK])
    idp.up = False
    with pytest.raises(IdpUnavailableError):
        await make_verifier(idp).verify(sign(claims()))


async def test_idp_down_with_stale_cache_still_verifies() -> None:
    idp, clock = FakeIdp([JWK]), Clock()
    verifier = make_verifier(idp, clock)
    await verifier.verify(sign(claims()))
    idp.up = False
    clock.now += 601  # cache expired
    result = await verifier.verify(sign(claims()))
    assert result.sub == "user-123"


async def test_cache_avoids_refetch_within_ttl() -> None:
    idp = FakeIdp([JWK])
    verifier = make_verifier(idp)
    await verifier.verify(sign(claims()))
    await verifier.verify(sign(claims()))
    assert idp.calls == 1


async def test_unknown_kid_triggers_one_refetch() -> None:
    idp, clock = FakeIdp([JWK]), Clock()
    verifier = make_verifier(idp, clock)
    await verifier.verify(sign(claims()))
    idp.keys = [JWK, OTHER_JWK]  # key rotation
    clock.now += 31  # past the refetch cooldown
    result = await verifier.verify(sign(claims(), key=OTHER_KEY, kid="k2"))
    assert result.sub == "user-123"
    assert idp.calls == 2


async def test_unknown_kid_after_refetch_raises_auth_error() -> None:
    idp = FakeIdp([JWK])
    verifier = make_verifier(idp)
    with pytest.raises(AuthError):
        await verifier.verify(sign(claims(), key=OTHER_KEY, kid="k9"))
    assert idp.calls == 1  # the first fetch already ran; cooldown blocks a second


class SlowIdp(FakeIdp):
    """An IdP whose fetches take time, so concurrent requests overlap."""

    async def async_handler(self, request: httpx.Request) -> httpx.Response:
        import asyncio

        self.calls += 1
        await asyncio.sleep(0.05)
        if not self.up:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json={"keys": self.keys})


def make_slow_verifier(idp: SlowIdp, clock: Clock) -> TokenVerifier:
    client = httpx.AsyncClient(transport=httpx.MockTransport(idp.async_handler))
    cache = JwksCache(JWKS_URL, client, ttl_seconds=600, clock=clock)
    return TokenVerifier(cache, issuer=ISSUER, audience=AUDIENCE)


async def test_random_kids_do_not_cause_a_refetch_storm() -> None:
    import asyncio

    idp, clock = SlowIdp([JWK]), Clock()
    verifier = make_slow_verifier(idp, clock)
    await verifier.verify(sign(claims()))  # warm the cache
    tokens = [sign(claims(), key=OTHER_KEY, kid=f"random-{i}") for i in range(20)]
    results = await asyncio.gather(*(verifier.verify(t) for t in tokens), return_exceptions=True)
    assert all(isinstance(r, AuthError) for r in results)
    assert idp.calls <= 2  # initial fetch + at most one rate-limited refetch


async def test_stale_cache_with_idp_down_fetches_once_for_many_requests() -> None:
    import asyncio

    idp, clock = SlowIdp([JWK]), Clock()
    verifier = make_slow_verifier(idp, clock)
    await verifier.verify(sign(claims()))
    idp.up = False
    clock.now += 601  # cache expired
    calls_before = idp.calls
    results = await asyncio.gather(*(verifier.verify(sign(claims())) for _ in range(10)))
    assert all(r.sub == "user-123" for r in results)
    assert idp.calls - calls_before == 1


async def test_refetch_allowed_again_after_cooldown() -> None:
    idp, clock = FakeIdp([JWK]), Clock()
    verifier = make_verifier(idp, clock)
    await verifier.verify(sign(claims()))
    with pytest.raises(AuthError):
        await verifier.verify(sign(claims(), key=OTHER_KEY, kid="k2"))  # refetch, still unknown
    idp.keys = [JWK, OTHER_JWK]
    with pytest.raises(AuthError):
        await verifier.verify(sign(claims(), key=OTHER_KEY, kid="k2"))  # within cooldown
    clock.now += 31
    result = await verifier.verify(sign(claims(), key=OTHER_KEY, kid="k2"))
    assert result.sub == "user-123"


async def test_non_object_jwks_body_is_503_not_500() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["not", "a", "jwks"])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    verifier = TokenVerifier(JwksCache(JWKS_URL, client), issuer=ISSUER, audience=AUDIENCE)
    with pytest.raises(IdpUnavailableError):
        await verifier.verify(sign(claims()))
