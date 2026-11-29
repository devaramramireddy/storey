"""Shared fixtures. DB tests need the dev stack (`make infra-up`) or STOREY_TEST_DATABASE_URL."""

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

TEST_DATABASE_URL = os.environ.get(
    "STOREY_TEST_DATABASE_URL",
    "postgresql+asyncpg://storey:storey@localhost:5432/storey_test",
)
API_DIR = Path(__file__).resolve().parents[1]


def alembic_config() -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    return cfg


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    cfg = alembic_config()
    await asyncio.to_thread(command.downgrade, cfg, "base")
    await asyncio.to_thread(command.upgrade, cfg, "head")
    eng = create_async_engine(TEST_DATABASE_URL)
    yield eng
    await eng.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """One outer transaction per test, always rolled back."""
    async with engine.connect() as conn:
        trans = await conn.begin()
        yield conn
        if trans.is_active:
            await trans.rollback()


@pytest.fixture
def sessionmaker(connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """Sessions whose commits become savepoints inside the test transaction."""
    return async_sessionmaker(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )


@pytest.fixture
async def session(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with sessionmaker() as s:
        yield s


# --- API client fixtures -----------------------------------------------------

import httpx  # noqa: E402
from api_support import FakeQueue, FakeValkey, MapVerifier  # noqa: E402
from fastapi import FastAPI  # noqa: E402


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
