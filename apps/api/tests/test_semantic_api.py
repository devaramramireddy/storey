from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
from api_support import auth
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import (
    AuditEvent,
    Dataset,
    Membership,
    Relationship,
    Role,
    Snapshot,
    SnapshotColumn,
    User,
)


async def make_dataset(
    session: AsyncSession, ws: str, name: str, df: pl.DataFrame, types: dict[str, str], tmp: Path
) -> Dataset:
    alice = (await session.scalars(select(User).where(User.oidc_sub == "alice"))).one()
    ds = Dataset(workspace_id=ws, name=name, created_by=alice.id)
    session.add(ds)
    await session.flush()
    path = tmp / f"{name}.parquet"
    df.write_parquet(path)
    snap = Snapshot(
        dataset_id=ds.id,
        workspace_id=ws,
        path=str(path),
        source_sha256="0" * 64,
        row_count=df.height,
    )
    session.add(snap)
    await session.flush()
    for i, col in enumerate(df.columns):
        session.add(
            SnapshotColumn(
                snapshot_id=snap.id, position=i, name=col, original_name=col, type=types[col]
            )
        )
    ds.current_snapshot_id = snap.id
    await session.flush()
    return ds


@pytest.fixture
async def setup(client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path) -> dict[str, Any]:
    ws = (await client.post("/workspaces", json={"name": "Acme"}, headers=auth())).json()["id"]
    sales = pl.DataFrame(
        {
            "txn_id": ["T1", "T2", "T3", "T4"],
            "project_id": ["P1", "P1", "P2", "P2"],
            "price": [100.0, 200.0, 300.0, None],
            "status": ["Sold", "Sold", "Open", "Sold"],
        }
    )
    projects = pl.DataFrame({"project_id": ["P1", "P2"], "community": ["Marina", "JVC"]})
    dupes = pl.DataFrame({"project_id": ["P1", "P1"], "note": ["a", "b"]})
    s = await make_dataset(
        session,
        ws,
        "Sales",
        sales,
        {"txn_id": "string", "project_id": "string", "price": "decimal", "status": "string"},
        tmp_path,
    )
    p = await make_dataset(
        session, ws, "Projects", projects, {"project_id": "string", "community": "string"}, tmp_path
    )
    d = await make_dataset(
        session, ws, "Notes", dupes, {"project_id": "string", "note": "string"}, tmp_path
    )
    return {"ws": ws, "sales": str(s.id), "projects": str(p.id), "notes": str(d.id)}


def u(setup: dict[str, Any], path: str) -> str:
    return f"/workspaces/{setup['ws']}{path}"


async def post(
    client: httpx.AsyncClient, url: str, body: dict[str, Any], token: str = "token-alice"
) -> httpx.Response:
    return await client.post(url, json=body, headers=auth(token))


async def test_check_reports_kind_type_and_errors(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    ok = (
        await post(
            client,
            u(setup, "/formulas/check"),
            {"dataset_id": setup["sales"], "formula": "SUM([price])"},
        )
    ).json()
    assert ok == {"ok": True, "kind": "measure", "type": "number", "error": None}
    bad = (
        await post(
            client,
            u(setup, "/formulas/check"),
            {"dataset_id": setup["sales"], "formula": "[prise] + 1"},
        )
    ).json()
    assert bad["ok"] is False
    assert bad["error"] == {
        "message": "There is no column or measure called [prise]",
        "start": 0,
        "end": 7,
    }


async def test_preview_column_and_measure(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    col = (
        await post(
            client,
            u(setup, "/formulas/preview"),
            {"dataset_id": setup["sales"], "formula": "[price] * 2"},
        )
    ).json()
    assert col["kind"] == "column"
    assert col["columns"] == ["price", "Result"]
    assert col["rows"][0] == [100.0, 200.0]
    measure = (
        await post(
            client,
            u(setup, "/formulas/preview"),
            {"dataset_id": setup["sales"], "formula": "SUM([price])"},
        )
    ).json()
    assert measure == {"kind": "measure", "columns": ["Result"], "rows": [[600.0]]}
    bad = await post(
        client, u(setup, "/formulas/preview"), {"dataset_id": setup["sales"], "formula": "SUM("}
    )
    assert bad.status_code == 422


async def test_measures_and_calculated_fields_crud(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    calc = await post(
        client,
        u(setup, f"/datasets/{setup['sales']}/calculated-fields"),
        {"name": "Sold price", "formula": 'IF([status]="Sold", [price], 0)'},
    )
    assert calc.status_code == 201
    assert calc.json()["type"] == "number"
    total = await post(
        client,
        u(setup, "/measures"),
        {
            "dataset_id": setup["sales"],
            "name": "Total Sales",
            "formula": "SUM([Sold price])",
            "format": "currency",
            "currency": "AED",
        },
    )
    assert total.status_code == 201
    deals = await post(
        client,
        u(setup, "/measures"),
        {"dataset_id": setup["sales"], "name": "Deals", "formula": "COUNT([txn_id])"},
    )
    avg = await post(
        client,
        u(setup, "/measures"),
        {"dataset_id": setup["sales"], "name": "Avg", "formula": "DIVIDE([Total Sales], [Deals])"},
    )
    assert deals.status_code == avg.status_code == 201

    updated = await client.patch(
        u(setup, f"/measures/{total.json()['id']}"),
        json={"formula": "SUM([price])"},
        headers=auth(),
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2

    model = (await client.get(u(setup, "/model"), headers=auth())).json()
    sales = next(d for d in model["datasets"] if d["name"] == "Sales")
    assert [m["name"] for m in sales["measures"]] == ["Avg", "Deals", "Total Sales"]
    assert sales["calculated"][0]["name"] == "Sold price"
    assert any(f["name"] == "SUM" for f in model["functions"])
    actions = set(
        (
            await session.scalars(
                select(AuditEvent.action).where(AuditEvent.action.like("model.%"))
            )
        ).all()
    )
    assert {"model.calculated.create", "model.measure.create", "model.measure.update"} <= actions


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ({"name": "Bad", "formula": "[price] + 1"}, "needs an aggregate"),
        ({"name": "price", "formula": "SUM([price])"}, "already used"),
        ({"name": "X", "formula": "SUM([nope])"}, "no column or measure"),
        ({"name": "", "formula": "SUM([price])"}, "Name"),
    ],
)
async def test_invalid_measures_are_422(
    client: httpx.AsyncClient, setup: dict[str, Any], body: dict[str, Any], fragment: str
) -> None:
    response = await post(client, u(setup, "/measures"), {"dataset_id": setup["sales"], **body})
    assert response.status_code == 422
    assert fragment in response.text


async def test_calculated_field_with_aggregate_is_422(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    response = await post(
        client,
        u(setup, f"/datasets/{setup['sales']}/calculated-fields"),
        {"name": "c", "formula": "SUM([price])"},
    )
    assert response.status_code == 422
    assert "can't use aggregates" in response.text


async def test_cycles_are_422(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    a = await post(
        client,
        u(setup, f"/datasets/{setup['sales']}/calculated-fields"),
        {"name": "a", "formula": "[price] + 1"},
    )
    await post(
        client,
        u(setup, f"/datasets/{setup['sales']}/calculated-fields"),
        {"name": "b", "formula": "[a] + 1"},
    )
    response = await client.patch(
        u(setup, f"/datasets/{setup['sales']}/calculated-fields/{a.json()['id']}"),
        json={"formula": "[b] + 1"},
        headers=auth(),
    )
    assert response.status_code == 422
    assert "refers to itself" in response.text


async def test_delete_with_dependants_is_409(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    deals = (
        await post(
            client,
            u(setup, "/measures"),
            {"dataset_id": setup["sales"], "name": "Deals", "formula": "COUNT([txn_id])"},
        )
    ).json()
    await post(
        client,
        u(setup, "/measures"),
        {
            "dataset_id": setup["sales"],
            "name": "Per deal",
            "formula": "DIVIDE(SUM([price]), [Deals])",
        },
    )
    response = await client.delete(u(setup, f"/measures/{deals['id']}"), headers=auth())
    assert response.status_code == 409
    assert "[Per deal]" in response.text


async def test_relationships_and_query(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    rel = await post(
        client,
        u(setup, "/relationships"),
        {
            "from_dataset_id": setup["sales"],
            "from_column": "project_id",
            "to_dataset_id": setup["projects"],
            "to_column": "project_id",
            "cardinality": "many_to_one",
        },
    )
    assert rel.status_code == 201
    await post(
        client,
        u(setup, "/measures"),
        {"dataset_id": setup["sales"], "name": "Total", "formula": "SUM([price])"},
    )
    result = await post(
        client,
        u(setup, "/query"),
        {
            "dataset_id": setup["sales"],
            "measures": ["Total"],
            "dimensions": [{"field": "Projects.community"}],
            "sort": [["Projects.community", "asc"]],
        },
    )
    assert result.status_code == 200
    assert result.json() == {
        "columns": ["Projects.community", "Total"],
        "rows": [["JVC", 300.0], ["Marina", 300.0]],
        "truncated": False,
    }


async def test_many_to_one_target_must_be_unique(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    response = await post(
        client,
        u(setup, "/relationships"),
        {
            "from_dataset_id": setup["sales"],
            "from_column": "project_id",
            "to_dataset_id": setup["notes"],
            "to_column": "project_id",
            "cardinality": "many_to_one",
        },
    )
    assert response.status_code == 422
    assert "only once" in response.text


async def test_query_errors_are_422(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    response = await post(
        client, u(setup, "/query"), {"dataset_id": setup["sales"], "measures": ["Nope"]}
    )
    assert response.status_code == 422


async def test_viewer_is_forbidden_and_other_workspace_hidden(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=setup["ws"], role=Role.VIEWER))
    await session.flush()
    assert (await client.get(u(setup, "/model"), headers=auth("token-bob"))).status_code == 403
    other = (
        await client.post("/workspaces", json={"name": "B"}, headers=auth("token-bob"))
    ).json()["id"]
    response = await post(
        client,
        f"/workspaces/{other}/formulas/check",
        {"dataset_id": setup["sales"], "formula": "1"},
        "token-bob",
    )
    assert response.status_code == 404


async def test_steward_can_read_but_not_write(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=setup["ws"], role=Role.STEWARD))
    await session.flush()
    assert (await client.get(u(setup, "/model"), headers=auth("token-bob"))).status_code == 200
    response = await post(
        client,
        u(setup, "/measures"),
        {"dataset_id": setup["sales"], "name": "T", "formula": "SUM([price])"},
        "token-bob",
    )
    assert response.status_code == 403


async def test_relationship_on_calculated_column_is_422(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    await post(
        client,
        u(setup, f"/datasets/{setup['sales']}/calculated-fields"),
        {"name": "pid", "formula": "[project_id]"},
    )
    response = await post(
        client,
        u(setup, "/relationships"),
        {
            "from_dataset_id": setup["sales"],
            "from_column": "pid",
            "to_dataset_id": setup["projects"],
            "to_column": "project_id",
            "cardinality": "many_to_one",
        },
    )
    assert response.status_code == 422
    assert "real column" in response.text


async def test_division_by_zero_preview_is_blank_not_500(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    response = await post(
        client,
        u(setup, "/formulas/preview"),
        {"dataset_id": setup["sales"], "formula": "[price] / 0"},
    )
    assert response.status_code == 200
    assert response.json()["rows"][0] == [100.0, None]


async def test_broken_relationship_is_reported_in_model(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    rel = await post(
        client,
        u(setup, "/relationships"),
        {
            "from_dataset_id": setup["sales"],
            "from_column": "project_id",
            "to_dataset_id": setup["projects"],
            "to_column": "project_id",
            "cardinality": "many_to_one",
        },
    )
    row = await session.get(Relationship, rel.json()["id"])
    assert row is not None
    row.error = "Each [project_id] must appear only once in Projects"
    await session.flush()
    model = (await client.get(u(setup, "/model"), headers=auth())).json()
    assert (
        model["relationships"][0]["error"] == "Each [project_id] must appear only once in Projects"
    )
    await post(
        client,
        u(setup, "/measures"),
        {"dataset_id": setup["sales"], "name": "Total", "formula": "SUM([price])"},
    )
    result = await post(
        client,
        u(setup, "/query"),
        {
            "dataset_id": setup["sales"],
            "measures": ["Total"],
            "dimensions": [{"field": "Projects.community"}],
        },
    )
    assert result.status_code == 422
    assert "only once" in result.text
