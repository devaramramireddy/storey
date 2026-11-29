"""Test helpers shared by API tests (importable, unlike conftest)."""

from storey_api.auth import AuthError, TokenClaims

USERS = {
    "token-alice": TokenClaims(sub="alice", email="alice@example.com", name="Alice", sid="sa"),
    "token-bob": TokenClaims(sub="bob", email="bob@example.com", name="Bob", sid="sb"),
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


class FakeQueue:
    """Records enqueued jobs instead of sending them to Valkey."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[object, ...]]] = []

    async def enqueue_job(self, function: str, *args: object) -> None:
        self.jobs.append((function, args))
