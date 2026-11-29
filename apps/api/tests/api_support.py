"""Test helpers shared by API tests (importable, unlike conftest)."""

from storey_api.auth import AuthError, TokenClaims

USERS = {
    "token-alice": TokenClaims(
        sub="alice", email="alice@example.com", name="Alice", sid="sa", email_verified=True
    ),
    "token-bob": TokenClaims(
        sub="bob", email="bob@example.com", name="Bob", sid="sb", email_verified=True
    ),
    # Claims bob's address without having verified it.
    "token-unverified": TokenClaims(sub="unverified", email="bob@example.com", name="M", sid="sm"),
    "token-carol": TokenClaims(
        sub="carol", email="carol@example.com", name="Carol", sid="sc", email_verified=True
    ),
}


def auth(token: str = "token-alice", **headers: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **headers}


class MapVerifier:
    async def verify(self, token: str) -> TokenClaims:
        try:
            return USERS[token]
        except KeyError:
            raise AuthError("unknown test token") from None


class FakeValkey:
    """Implements the one command the API uses: SET key value NX EX seconds."""

    def __init__(self) -> None:
        self.data: dict[str, tuple[str, int | None]] = {}

    async def set(
        self, key: str, value: str, *, nx: bool = False, ex: int | None = None
    ) -> bool | None:
        if nx and key in self.data:
            return None
        self.data[key] = (value, ex)
        return True

    async def incr(self, key: str) -> int:
        value = int(self.data.get(key, ("0", None))[0]) + 1
        self.data[key] = (str(value), self.data.get(key, ("", None))[1])
        return value

    async def incrby(self, key: str, amount: int) -> int:
        value = int(self.data.get(key, ("0", None))[0]) + amount
        self.data[key] = (str(value), self.data.get(key, ("", None))[1])
        return value

    async def get(self, key: str) -> str | None:
        value = self.data.get(key)
        return value[0] if value else None

    async def expire(self, key: str, seconds: int) -> bool:
        if key not in self.data:
            return False
        self.data[key] = (self.data[key][0], seconds)
        return True


class FakeQueue:
    """Records enqueued jobs instead of sending them to Valkey."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[object, ...]]] = []

    async def enqueue_job(self, function: str, *args: object) -> None:
        self.jobs.append((function, args))
