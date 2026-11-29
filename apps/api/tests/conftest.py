"""Shared fixtures. DB tests need the dev stack (`make infra-up`) or STOREY_TEST_DATABASE_URL."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

# --- API client fixtures -----------------------------------------------------
import httpx
import pytest
from api_support import FakeQueue, FakeValkey, MapVerifier
from db_fixtures import connection, engine, session, sessionmaker  # noqa: F401
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.fixture
def valkey() -> FakeValkey:
    return FakeValkey()


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def storage(tmp_path: Path) -> Any:
    from storey_api.storage import LocalStorage

    return LocalStorage(tmp_path / "data")


@pytest.fixture
def app(
    sessionmaker: async_sessionmaker[AsyncSession],
    valkey: FakeValkey,
    queue: FakeQueue,
    storage: Any,
) -> FastAPI:
    from storey_api.db import get_session
    from storey_api.deps import get_queue, get_storage, get_valkey, get_verifier
    from storey_api.main import create_app

    application = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as s, s.begin():
            yield s

    application.dependency_overrides[get_session] = session_override
    application.dependency_overrides[get_verifier] = MapVerifier
    application.dependency_overrides[get_valkey] = lambda: valkey
    application.dependency_overrides[get_queue] = lambda: queue
    application.dependency_overrides[get_storage] = lambda: storage
    return application


@pytest.fixture
def client(app: Any) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")
