import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from api_support import FakeQueue, auth
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import AuditEvent, Dataset, Snapshot, Upload
from storey_ingest.propose import propose
from storey_ingest.schema import table_to_dict

CSV = b"City,Units,Price\nDubai,5,1.5\nAbu Dhabi,7,2\n"


async def workspace(client: httpx.AsyncClient, token: str = "token-alice") -> str:
    return str(
        (await client.post("/workspaces", json={"name": "Acme"}, headers=auth(token))).json()["id"]
    )


async def ready_upload(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path, ws: str
) -> str:
    """An upload the worker has already proposed a schema for."""
    response = await client.post(
        f"/workspaces/{ws}/uploads", files={"file": ("a.csv", CSV, "text/csv")}, headers=auth()
    )
    upload = await session.get_one(Upload, response.json()["id"])
    src = tmp_path / "a.csv"
    src.write_bytes(CSV)
    upload.proposal = {"format": "csv", "tables": [table_to_dict(t) for t in propose(src, "csv")]}
    upload.status = "awaiting_confirmation"
    await session.flush()
    return str(upload.id)


def body(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "table_key": "main",
        "dataset": {"new_name": "Sales"},
        "columns": [
            {"source": "City", "name": "city", "type": "string", "include": True},
            {"source": "Units", "name": "units", "type": "integer", "include": True},
            {"source": "Price", "name": "Price", "type": "decimal", "include": False},
        ],
    }
    base.update(overrides)
    return base


async def confirm(
    client: httpx.AsyncClient, ws: str, upload_id: str, payload: dict[str, Any]
) -> httpx.Response:
    return await client.post(
        f"/workspaces/{ws}/uploads/{upload_id}/confirm", json=payload, headers=auth()
    )


async def test_confirm_creates_dataset_and_queues_build(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path, queue: FakeQueue
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    response = await confirm(client, ws, upload_id, body())
    assert response.status_code == 202
    assert response.json()["status"] == "building"
    upload = await session.get_one(Upload, upload_id)
    await session.refresh(upload)
    dataset = await session.get_one(Dataset, upload.dataset_id)
    assert dataset.name == "Sales"
    assert upload.confirmation is not None
    assert upload.confirmation["columns"][1] == {
        "source": "Units",
        "name": "units",
        "type": "integer",
        "include": True,
        "format": None,
    }
    assert queue.jobs[-1] == ("build_snapshot", (upload_id,))
    assert (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "upload.confirm"))
    ).one()


async def test_confirm_twice_is_409(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    assert (await confirm(client, ws, upload_id, body())).status_code == 202
    second = await confirm(client, ws, upload_id, body(dataset={"new_name": "Other"}))
    assert second.status_code == 409


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"table_key": "nope"}, "table"),
        ({"columns": [{"source": "Zzz", "name": "z", "type": "string", "include": True}]}, "Zzz"),
        ({"columns": [{"source": "City", "name": "c", "type": "money", "include": True}]}, ""),
        (
            {"columns": [{"source": "City", "name": "city", "type": "string", "include": False}]},
            "at least one column",
        ),
        (
            {
                "columns": [
                    {"source": "City", "name": "x", "type": "string", "include": True},
                    {"source": "Units", "name": "X", "type": "integer", "include": True},
                ]
            },
            "used twice",
        ),
        ({"dataset": {"new_name": "  "}}, "Dataset name"),
        ({"dataset": {}}, "new dataset name or an existing dataset"),
        ({"dataset": {"dataset_id": str(uuid.uuid4())}}, "Dataset not found"),
    ],
    ids=[
        "table",
        "unknown-col",
        "bad-type",
        "all-excluded",
        "dup-names",
        "blank-ds",
        "no-target",
        "missing-ds",
    ],
)
async def test_invalid_confirmations_are_422(
    client: httpx.AsyncClient,
    session: AsyncSession,
    tmp_path: Path,
    overrides: dict[str, Any],
    message: str,
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    response = await confirm(client, ws, upload_id, body(**overrides))
    assert response.status_code == 422
    assert message in response.text


async def test_duplicate_dataset_name_is_422(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    first = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, first, body())
    second = await ready_upload(client, session, tmp_path, ws)
    response = await confirm(client, ws, second, body(dataset={"new_name": "sales"}))
    assert response.status_code == 422
    assert "already exists" in response.text


async def test_new_version_of_existing_dataset(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    first = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, first, body())
    dataset_id = str((await session.get_one(Upload, first)).dataset_id)
    second = await ready_upload(client, session, tmp_path, ws)
    response = await confirm(client, ws, second, body(dataset={"dataset_id": dataset_id}))
    assert response.status_code == 202
    assert str(response.json()["dataset_id"]) == dataset_id


async def make_snapshots(session: AsyncSession, dataset: Dataset, count: int) -> list[Snapshot]:
    snaps = []
    for i in range(count):
        snap = Snapshot(
            dataset_id=dataset.id,
            workspace_id=dataset.workspace_id,
            path=f"/x/{i}.parquet",
            source_sha256="0" * 64,
            row_count=10 + i,
        )
        session.add(snap)
        await session.flush()
        snaps.append(snap)
    dataset.current_snapshot_id = snaps[-1].id
    await session.flush()
    return snaps


async def test_list_datasets_and_snapshots(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, upload_id, body())
    dataset = await session.get_one(Dataset, (await session.get_one(Upload, upload_id)).dataset_id)
    snaps = await make_snapshots(session, dataset, 2)

    listed = (await client.get(f"/workspaces/{ws}/datasets", headers=auth())).json()
    assert [d["name"] for d in listed] == ["Sales"]
    assert listed[0]["current_snapshot"]["row_count"] == 11
    assert listed[0]["pinned"] is False

    history = (
        await client.get(f"/workspaces/{ws}/datasets/{dataset.id}/snapshots", headers=auth())
    ).json()
    assert [s["id"] for s in history] == [str(snaps[1].id), str(snaps[0].id)]


async def test_pin_and_unpin(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, upload_id, body())
    dataset = await session.get_one(Dataset, (await session.get_one(Upload, upload_id)).dataset_id)
    old, new = await make_snapshots(session, dataset, 2)
    base = f"/workspaces/{ws}/datasets/{dataset.id}/pin"

    pinned = await client.post(base, json={"snapshot_id": str(old.id)}, headers=auth())
    assert pinned.status_code == 200
    assert pinned.json()["pinned"] is True
    assert pinned.json()["current_snapshot"]["id"] == str(old.id)

    unpinned = await client.delete(base, headers=auth())
    assert unpinned.json()["pinned"] is False
    assert unpinned.json()["current_snapshot"]["id"] == str(new.id)
    actions = (
        await session.scalars(
            select(AuditEvent.action).where(AuditEvent.action.like("dataset.%pin"))
        )
    ).all()
    assert sorted(actions) == ["dataset.pin", "dataset.unpin"]


async def test_pin_snapshot_of_other_dataset_is_422(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, upload_id, body())
    dataset = await session.get_one(Dataset, (await session.get_one(Upload, upload_id)).dataset_id)
    response = await client.post(
        f"/workspaces/{ws}/datasets/{dataset.id}/pin",
        json={"snapshot_id": str(uuid.uuid4())},
        headers=auth(),
    )
    assert response.status_code == 422


async def test_other_workspace_datasets_are_hidden(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, upload_id, body())
    dataset_id = (await session.get_one(Upload, upload_id)).dataset_id
    other = await workspace(client, "token-bob")
    assert (
        await client.get(f"/workspaces/{other}/datasets", headers=auth("token-bob"))
    ).json() == []
    response = await client.get(
        f"/workspaces/{other}/datasets/{dataset_id}/snapshots", headers=auth("token-bob")
    )
    assert response.status_code == 404
    response = await client.post(
        f"/workspaces/{other}/uploads/{upload_id}/confirm", json=body(), headers=auth("token-bob")
    )
    assert response.status_code == 404


async def test_pinning_fills_missing_classifications_fail_closed(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    from storey_api.models import DatasetColumn, SnapshotColumn

    ws = await workspace(client)
    upload_id = await ready_upload(client, session, tmp_path, ws)
    await confirm(client, ws, upload_id, body())
    dataset = await session.get_one(Dataset, (await session.get_one(Upload, upload_id)).dataset_id)
    old, _ = await make_snapshots(session, dataset, 2)
    session.add(
        SnapshotColumn(
            snapshot_id=old.id, position=0, name="mystery", original_name="mystery", type="string"
        )
    )
    await session.flush()
    await client.post(
        f"/workspaces/{ws}/datasets/{dataset.id}/pin",
        json={"snapshot_id": str(old.id)},
        headers=auth(),
    )
    row = (
        await session.scalars(select(DatasetColumn).where(DatasetColumn.name == "mystery"))
    ).one()
    assert (row.classification, row.reviewed) == ("restricted", False)
