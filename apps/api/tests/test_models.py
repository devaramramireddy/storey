import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import AuditEvent, Membership, Role, User, Workspace


async def _user(session: AsyncSession, sub: str = "sub-1") -> User:
    user = User(oidc_sub=sub, email=f"{sub}@example.com", display_name="Test User")
    session.add(user)
    await session.flush()
    return user


async def test_audit_event_rejects_update(session: AsyncSession) -> None:
    session.add(AuditEvent(action="test.event"))
    await session.flush()
    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(text("UPDATE audit_event SET action = 'tampered'"))


async def test_audit_event_rejects_delete(session: AsyncSession) -> None:
    session.add(AuditEvent(action="test.event"))
    await session.flush()
    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(text("DELETE FROM audit_event"))


async def test_duplicate_membership_rejected(session: AsyncSession) -> None:
    user = await _user(session)
    ws = Workspace(name="Acme Realty", created_by=user.id)
    session.add(ws)
    await session.flush()
    session.add(Membership(user_id=user.id, workspace_id=ws.id, role=Role.OWNER))
    await session.flush()
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(Membership(user_id=user.id, workspace_id=ws.id, role=Role.VIEWER))
            await session.flush()


async def test_ids_are_time_ordered_uuid7(session: AsyncSession) -> None:
    first = await _user(session, "sub-a")
    second = await _user(session, "sub-b")
    assert first.id.version == 7
    assert first.id < second.id
