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
            sm.Measure("Last email", "MAX([email])"),
            sm.Measure("Median email len", "MEDIAN(LEN([email]))"),
            sm.Measure("Wrapped", "DIVIDE([Last email], 1)"),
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


def test_order_statistics_show_one_rows_value() -> None:
    # MIN/MAX/MEDIAN return an actual value from one row, even in groups of k (review I3).
    for measure in ["Last email", "Median email len", "Wrapped"]:
        assert uses_of({"id": "k", "type": "kpi", "dataset_id": DS, "measure": measure}) == {
            ("email", True)
        }, measure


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


# --- publish / unpublish ------------------------------------------------------

from api_support import FakeQueue  # noqa: E402

from storey_api.models import AuditEvent, Publication, PublicationGrant  # noqa: E402


async def publish(
    client: httpx.AsyncClient, s: dict[str, Any], body: dict[str, Any]
) -> httpx.Response:
    return await client.post(
        f"/workspaces/{s['ws']}/dashboards/{s['d']['id']}/publish", json=body, headers=auth()
    )


def source_bar(ds: str) -> dict[str, Any]:
    return {
        "id": "b2",
        "type": "bar",
        "dataset_id": ds,
        "measures": ["Leads"],
        "dimension": "source",
    }


async def test_publish_is_blocked_by_privacy_issues(
    client: httpx.AsyncClient, setup: dict[str, Any], queue: FakeQueue
) -> None:
    await save_widgets(
        client,
        setup,
        [
            {
                "id": "b1",
                "type": "bar",
                "dataset_id": setup["ds"],
                "measures": ["Leads"],
                "dimension": "email",
            }
        ],
    )
    response = await publish(client, setup, {"visibility": "public", "k": 5})
    assert response.status_code == 422
    assert response.json()["detail"]["issues"][0]["column"] == "email"
    assert queue.jobs == []


async def test_publish_queues_the_extract_and_keeps_the_slug(
    client: httpx.AsyncClient, setup: dict[str, Any], queue: FakeQueue, session: AsyncSession
) -> None:
    await save_widgets(client, setup, [source_bar(setup["ds"])])
    first = await publish(client, setup, {"visibility": "public", "k": 5})
    assert first.status_code == 202
    body = first.json()
    assert (
        len(body["slug"]) == 22
        and body["status"] == "building"
        and body["url"] == f"/p/{body['slug']}"
    )
    pub = (await session.scalars(select(Publication))).one()
    assert queue.jobs[-1] == ("build_publication", (str(pub.id), str(pub.build_id)))
    assert pub.spec["pages"][0]["widgets"][0]["id"] == "b2"
    again = await publish(
        client,
        setup,
        {
            "visibility": "invited",
            "k": 7,
            "emails": ["Bob@Example.com", "bob@example.com", "eve@example.com"],
        },
    )
    assert again.json()["slug"] == body["slug"]
    assert again.json()["url"] == f"/v/{body['slug']}"
    grants = sorted((await session.scalars(select(PublicationGrant.email))).all())
    assert grants == ["bob@example.com", "eve@example.com"]
    assert (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "publication.publish"))
    ).all()


async def test_invited_needs_emails_and_k_is_at_least_five(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    await save_widgets(client, setup, [source_bar(setup["ds"])])
    assert (await publish(client, setup, {"visibility": "invited", "k": 5})).status_code == 422
    assert (await publish(client, setup, {"visibility": "public", "k": 2})).status_code == 422
    assert (
        await publish(client, setup, {"visibility": "invited", "k": 5, "emails": ["not-an-email"]})
    ).status_code == 422


async def test_row_level_tables_need_confirmation_when_public(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    await save_widgets(
        client,
        setup,
        [
            {
                "id": "t1",
                "type": "table",
                "dataset_id": setup["ds"],
                "dimensions": ["source"],
                "measures": [],
            }
        ],
    )
    blocked = await publish(client, setup, {"visibility": "public", "k": 5})
    assert blocked.status_code == 422
    assert "row" in blocked.text.lower()
    assert (
        await publish(client, setup, {"visibility": "public", "k": 5, "confirm_row_level": True})
    ).status_code == 202
    assert (await publish(client, setup, {"visibility": "private", "k": 5})).status_code == 202


async def test_unpublish_removes_the_extract(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession, storage: Any
) -> None:
    await save_widgets(client, setup, [source_bar(setup["ds"])])
    await publish(client, setup, {"visibility": "public", "k": 5})
    pub = (await session.scalars(select(Publication))).one()
    extract = storage.extract_path(pub.workspace_id, pub.id)
    extract.parent.mkdir(parents=True, exist_ok=True)
    extract.write_text("{}")
    pub.extract_path, pub.status = str(extract), "live"
    await session.flush()
    status = (
        await client.get(
            f"/workspaces/{setup['ws']}/dashboards/{setup['d']['id']}/publication", headers=auth()
        )
    ).json()
    assert status["status"] == "live" and status["visibility"] == "public"
    response = await client.delete(
        f"/workspaces/{setup['ws']}/dashboards/{setup['d']['id']}/publication", headers=auth()
    )
    assert response.status_code == 204
    await session.refresh(pub)
    assert pub.status == "unpublished" and pub.extract_path is None
    assert not extract.exists()


async def test_only_owner_can_configure_publication_chat(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    await save_widgets(client, setup, [source_bar(setup["ds"])])
    await publish(client, setup, {"visibility": "public", "k": 5})
    url = f"/workspaces/{setup['ws']}/dashboards/{setup['d']['id']}/publication/chat"
    changed = await client.patch(
        url,
        json={"enabled": False, "monthly_token_budget": 25_000},
        headers=auth(),
    )
    assert changed.status_code == 200
    assert changed.json()["chat_enabled"] is False
    assert changed.json()["monthly_token_budget"] == 25_000
    pub = (await session.scalars(select(Publication))).one()
    assert pub.chat_enabled is False and pub.monthly_token_budget == 25_000
    event = (
        await session.scalars(
            select(AuditEvent).where(AuditEvent.action == "publication.chat_settings")
        )
    ).one()
    assert event.details == {"enabled": False, "monthly_token_budget": 25_000}

    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=setup["ws"], role=Role.EDITOR))
    await session.flush()
    denied = await client.patch(
        url,
        json={"enabled": True, "monthly_token_budget": 50_000},
        headers=auth("token-bob"),
    )
    assert denied.status_code == 403


async def test_check_reports_how_many_filter_combinations_will_be_precomputed(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    await save_widgets(
        client,
        setup,
        [
            source_bar(setup["ds"]),
            {
                "id": "f1",
                "type": "filter",
                "dataset_id": setup["ds"],
                "field": "source",
                "control": "dropdown",
            },
        ],
    )
    body = (
        await client.post(
            f"/workspaces/{setup['ws']}/dashboards/{setup['d']['id']}/publish/check",
            json={"visibility": "public", "k": 5},
            headers=auth(),
        )
    ).json()
    assert body["combinations"] == 1  # one-row sources are never listed as choices
    assert body["max_combinations"] == 2000


async def test_check_issues_link_to_the_dataset(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    await save_widgets(
        client,
        setup,
        [
            {
                "id": "b1",
                "type": "bar",
                "dataset_id": setup["ds"],
                "measures": ["Leads"],
                "dimension": "email",
            }
        ],
    )
    body = (
        await client.post(
            f"/workspaces/{setup['ws']}/dashboards/{setup['d']['id']}/publish/check",
            json={"visibility": "public", "k": 5},
            headers=auth(),
        )
    ).json()
    assert body["issues"][0]["dataset_id"] == setup["ds"]


async def test_deleting_a_dashboard_removes_its_published_data(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession, storage: Any
) -> None:
    await save_widgets(client, setup, [source_bar(setup["ds"])])
    await publish(client, setup, {"visibility": "public", "k": 5})
    pub = (await session.scalars(select(Publication))).one()
    extract = storage.extract_path(pub.workspace_id, pub.id).with_name("extract-abc.json")
    extract.parent.mkdir(parents=True, exist_ok=True)
    extract.write_text("{}")
    r = await client.delete(
        f"/workspaces/{setup['ws']}/dashboards/{setup['d']['id']}", headers=auth()
    )
    assert r.status_code == 204
    assert not extract.exists()
