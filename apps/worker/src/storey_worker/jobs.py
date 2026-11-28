from typing import Any


async def ping(ctx: dict[str, Any]) -> str:
    """Liveness job used to check the worker end to end."""
    return "pong"
