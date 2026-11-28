from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from storey_api.config import get_settings


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """One transaction per request: commits on success, rolls back on any exception."""
    async with get_sessionmaker()() as session, session.begin():
        yield session


# scope="function": the transaction commits before the response status is sent,
# so a failed COMMIT becomes a 500 instead of a misleading 2xx.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
