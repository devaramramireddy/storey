import copy
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
from api_support import auth
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import (
    Dataset,
    DatasetColumn,
    Membership,
    Role,
    Snapshot,
    SnapshotColumn,
    User,
)
from storey_api.publishing import field_uses
from storey_semantic import model as sm

DS = "ds-leads"


def leads_model() -> sm.SemanticModel:
    ds = sm.Dataset(
        DS,
        "Leads",
        "/x.parquet",
        [
            sm.Column("lead_id", "string"),
            sm.Column("email", "string"),
            sm.Column("source", "string"),
            sm.Column("created", "date"),
        ],
        calculated=[
            sm.CalculatedColumn("Domain", 'CONCAT("@", [email])'),
            sm.CalculatedColumn("Src", "UPPER([source])"),
        ],
        measures=[
            sm.Measure("Leads", "COUNT([email])"),
            sm.Measure("Per source", "DIVIDE([Leads], COUNTDISTINCT([source]))"),
        ],
    )
    return sm.SemanticModel([ds], [])


def uses_of(widget: dict[str, Any]) -> set[tuple[str, bool]]:
    spec = {"pages": [{"id": "p", "widgets": [widget]}]}
    uses, _ = field_uses(spec, leads_model())
    return {(u.column, u.exposed) for u in uses}


def test_bar_dimension_is_exposed_and_measure_columns_aggregated() -> None:
    assert uses_of(
        {"id": "b", "type": "bar", "dataset_id": DS, "measures": ["Leads"], "dimension": "source"}
    ) == {("source", True), ("email", False)}


def test_calculated_dimension_exposes_its_columns() -> None:
    assert ("email", True) in uses_of(
        {"id": "b", "type": "bar", "dataset_id": DS, "measures": ["Leads"], "dimension": "Domain"}
    )


def test_nested_measures_resolve_to_columns() -> None:
    assert uses_of({"id": "k", "type": "kpi", "dataset_id": DS, "measure": "Per source"}) == {
        ("email", False),
        ("source", False),
    }


def test_filters_kpi_time_and_table_rows_are_exposed() -> None:
    assert ("source", True) in uses_of(
        {"id": "f", "type": "filter", "dataset_id": DS, "field": "Src", "control": "dropdown"}
    )
    assert ("created", True) in uses_of(
        {
            "id": "k",
            "type": "kpi",
            "dataset_id": DS,
            "measure": "Leads",
            "time_field": "created",
            "grain": "month",
        }
    )
    assert ("lead_id", True) in uses_of(
        {"id": "t", "type": "table", "dataset_id": DS, "dimensions": ["lead_id"], "measures": []}
    )


def test_row_level_tables_are_listed() -> None:
    spec = {
        "pages": [
            {
                "id": "p",
                "widgets": [
                    {
                        "id": "t1",
                        "type": "table",
                        "title": "All leads",
                        "dataset_id": DS,
                        "dimensions": ["lead_id"],
                        "measures": [],
                    },
                    {
                        "id": "t2",
                        "type": "table",
                        "dataset_id": DS,
                        "dimensions": ["source"],
                        "measures": ["Leads"],
                    },
                ],
            }
        ]
    }
    _, row_level = field_uses(spec, leads_model())
    assert [t["widget_id"] for t in row_level] == ["t1"]


# --- endpoint ------------------------------------------------------------------


@pytest.fixture
async def setup(client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path) -> dict[str, Any]:
    ws = (await client.post("/workspaces", json={"name": "Acme"}, headers=auth())).json()["id"]
    alice = (await session.scalars(select(User).where(User.oidc_sub == "alice"))).one()
    ds = Dataset(workspace_id=ws, name="Leads", created_by=alice.id)
    session.add(ds)
    await session.flush()
    path = tmp_path / "leads.parquet"
    pl.DataFrame(
        {"email": ["a@example.com", "b@example.com"], "source": ["Web", "Portal"]}
    ).write_parquet(path)
    snap = Snapshot(
        dataset_id=ds.id, workspace_id=ws, path=str(path), source_sha256="0" * 64, row_count=2
    )
    session.add(snap)
    await session.flush()
    for i, name in enumerate(["email", "source"]):
        session.add(
            SnapshotColumn(
                snapshot_id=snap.id, position=i, name=name, original_name=name, type="string"
            )
        )
    session.add(
        DatasetColumn(
            dataset_id=ds.id,
            name="email",
            type="string",
            classification="confidential",
            pii_type="email",
            detected_classification="confidential",
            detected_pii_type="email",
            source="detected",
            reviewed=True,
        )
    )
    session.add(
        DatasetColumn(
            dataset_id=ds.id,
            name="source",
            type="string",
            classification="internal",
            detected_classification="internal",
            source="detected",
            reviewed=True,
        )
    )
    ds.current_snapshot_id = snap.id
    await session.flush()
    await client.post(
        f"/workspaces/{ws}/measures",
        json={"dataset_id": str(ds.id), "name": "Leads", "formula": "COUNT([email])"},
        headers=auth(),
    )
    d = (
        await client.post(f"/workspaces/{ws}/dashboards", json={"name": "Leads"}, headers=auth())
    ).json()
    return {"ws": ws, "ds": str(ds.id), "d": d}


async def save_widgets(
    client: httpx.AsyncClient, s: dict[str, Any], widgets: list[dict[str, Any]]
) -> None:
    spec = copy.deepcopy(s["d"]["spec"])
    spec["pages"][0]["widgets"] = widgets
    r = await client.put(
        f"/workspaces/{s['ws']}/dashboards/{s['d']['id']}/spec",
        json={"spec": spec, "revision": s["d"]["revision"]},
        headers=auth(),
    )
    assert r.status_code == 200, r.text
    s["d"] = r.json()


async def check(
    client: httpx.AsyncClient,
    s: dict[str, Any],
    body: dict[str, Any] | None = None,
    token: str = "token-alice",
) -> httpx.Response:
    return await client.post(
        f"/workspaces/{s['ws']}/dashboards/{s['d']['id']}/publish/check",
        json=body or {"visibility": "public", "k": 5},
        headers=auth(token),
    )


async def test_check_blocks_exposed_email(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    await save_widgets(
        client,
        setup,
        [
            {
                "id": "b1",
                "type": "bar",
                "title": "By email",
                "dataset_id": setup["ds"],
                "measures": ["Leads"],
                "dimension": "email",
            },
            {
                "id": "b2",
                "type": "bar",
                "dataset_id": setup["ds"],
                "measures": ["Leads"],
                "dimension": "source",
            },
        ],
    )
    body = (await check(client, setup)).json()
    assert [(i["widget_id"], i["column"]) for i in body["issues"]] == [("b1", "email")]
    assert "personal data" in body["issues"][0]["message"]


async def test_check_passes_when_email_is_only_counted(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    await save_widgets(
        client,
        setup,
        [
            {
                "id": "b2",
                "type": "bar",
                "dataset_id": setup["ds"],
                "measures": ["Leads"],
                "dimension": "source",
            }
        ],
    )
    assert (await check(client, setup)).json()["issues"] == []


async def test_k_below_five_is_rejected(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    assert (await check(client, setup, {"visibility": "public", "k": 3})).status_code == 422


async def test_viewer_cannot_check(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=setup["ws"], role=Role.VIEWER))
    await session.flush()
    assert (await check(client, setup, token="token-bob")).status_code == 403
