import hashlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from api_support import FakeQueue, auth
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import AuditEvent, Membership, Role, Upload, User, Workspace

CSV = b"city,units\nDubai,5\nAbu Dhabi,7\n"


async def workspace(client: httpx.AsyncClient, token: str = "token-alice") -> str:
    response = await client.post("/workspaces", json={"name": "Acme"}, headers=auth(token))
    return str(response.json()["id"])


async def upload(
    client: httpx.AsyncClient,
    ws: str,
    data: bytes = CSV,
    filename: str = "sales.csv",
    token: str = "token-alice",
) -> httpx.Response:
    return await client.post(
        f"/workspaces/{ws}/uploads",
        files={"file": (filename, data, "text/csv")},
        headers=auth(token),
    )


async def test_editor_upload_is_stored_hashed_and_queued(
    client: httpx.AsyncClient, session: AsyncSession, queue: FakeQueue, storage: Any
) -> None:
    ws = await workspace(client)
    response = await upload(client, ws)
    assert response.status_code == 202
    body = response.json()
    assert body["filename"] == "sales.csv"
    assert body["size_bytes"] == len(CSV)
    assert body["status"] == "pending"

    row = await session.get(Upload, body["id"])
    assert row is not None
    assert row.sha256 == hashlib.sha256(CSV).hexdigest()
    path = storage.upload_path(row.workspace_id, row.id, ".csv")
    assert Path(path).read_bytes() == CSV
    assert queue.jobs == [("ingest_upload", (body["id"],))]
    events = (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "upload.create"))
    ).all()
    assert len(events) == 1
    assert events[0].details == {"filename": "sales.csv", "size_bytes": len(CSV)}


async def test_get_upload_returns_status(client: httpx.AsyncClient) -> None:
    ws = await workspace(client)
    created = (await upload(client, ws)).json()
    response = await client.get(f"/workspaces/{ws}/uploads/{created['id']}", headers=auth())
    assert response.status_code == 200
    assert response.json()["status"] == "pending"
    assert response.json()["proposal"] is None


async def test_viewer_cannot_upload(client: httpx.AsyncClient, session: AsyncSession) -> None:
    ws = await workspace(client)
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=ws, role=Role.VIEWER))
    await session.flush()
    assert (await upload(client, ws, token="token-bob")).status_code == 403


async def test_non_member_gets_404(client: httpx.AsyncClient, queue: FakeQueue) -> None:
    ws = await workspace(client)
    assert (await upload(client, ws, token="token-bob")).status_code == 404
    assert queue.jobs == []


async def test_upload_over_limit_is_413_and_leaves_nothing(
    client: httpx.AsyncClient, session: AsyncSession, storage: Any, queue: FakeQueue
) -> None:
    ws = await workspace(client)
    await session.execute(update(Workspace).where(Workspace.id == ws).values(max_upload_mb=1))
    response = await upload(client, ws, data=b"a," * 600_000)
    assert response.status_code == 413
    assert response.json() == {"detail": "File is larger than the 1 MB limit for this workspace"}
    assert list(Path(storage.root).rglob("*.*")) == []
    assert (await session.scalars(select(Upload))).all() == []
    assert queue.jobs == []


async def test_hostile_filename_is_display_text_only(
    client: httpx.AsyncClient, session: AsyncSession, storage: Any
) -> None:
    ws = await workspace(client)
    body = (await upload(client, ws, filename="../../etc/pa\x00sswd.csv")).json()
    assert "\x00" not in body["filename"]
    assert body["filename"].startswith("../../etc/pa")
    files = [p for p in Path(storage.root).rglob("*") if p.is_file()]
    assert len(files) == 1
    assert ".." not in files[0].relative_to(storage.root).parts
    assert "passwd" not in str(files[0])


async def test_long_filename_trimmed(client: httpx.AsyncClient) -> None:
    ws = await workspace(client)
    body = (await upload(client, ws, filename="ب" * 300 + ".csv")).json()
    assert len(body["filename"]) == 255


async def test_missing_file_field_is_422(client: httpx.AsyncClient) -> None:
    ws = await workspace(client)
    response = await client.post(f"/workspaces/{ws}/uploads", data={"other": "x"}, headers=auth())
    assert response.status_code == 422
    assert response.json() == {"detail": "Choose a file to upload"}


async def test_empty_file_accepted_for_worker_to_reject(client: httpx.AsyncClient) -> None:
    ws = await workspace(client)
    assert (await upload(client, ws, data=b"")).status_code == 202


async def test_other_workspace_upload_is_404(client: httpx.AsyncClient) -> None:
    ws = await workspace(client)
    created = (await upload(client, ws)).json()
    other = await workspace(client, "token-bob")
    response = await client.get(
        f"/workspaces/{other}/uploads/{created['id']}", headers=auth("token-bob")
    )
    assert response.status_code == 404


def test_display_filename_strips_control_characters() -> None:
    from storey_api.uploads import display_filename, safe_extension

    assert display_filename("a\x00b\nc.csv") == "abc.csv"
    assert display_filename("   ") == "upload"
    assert safe_extension("../../x.CSV") == ".csv"
    assert safe_extension("evil.sh") == ".bin"


async def test_upload_without_content_length_is_411(client: httpx.AsyncClient) -> None:
    ws = await workspace(client)

    async def chunks() -> Any:
        yield b"--x\r\nContent-Disposition: form-data; name=file; filename=a.csv\r\n\r\n"
        yield b"a\n1\n\r\n--x--\r\n"

    response = await client.post(
        f"/workspaces/{ws}/uploads",
        content=chunks(),
        headers=auth(**{"Content-Type": "multipart/form-data; boundary=x"}),
    )
    assert response.status_code == 411


async def test_job_is_queued_only_after_commit(
    client: httpx.AsyncClient, queue: FakeQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession as Session

    events: list[str] = []
    original_commit = Session.commit

    async def commit(self: Session) -> None:
        events.append("commit")
        await original_commit(self)

    original_enqueue = queue.enqueue_job

    async def enqueue(function: str, *args: object) -> None:
        events.append(f"enqueue:{function}")
        await original_enqueue(function, *args)

    ws = await workspace(client)
    monkeypatch.setattr(Session, "commit", commit)
    monkeypatch.setattr(queue, "enqueue_job", enqueue)
    events.clear()
    assert (await upload(client, ws)).status_code == 202
    assert events.index("commit") < events.index("enqueue:ingest_upload")
