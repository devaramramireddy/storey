import copy
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
from api_support import auth
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import Dataset, Membership, Role, Snapshot, SnapshotColumn, User
from storey_api.widgets import FilterValue, WidgetIncomplete, plan_widget
from storey_semantic.query import DimensionRef, Filter

DS = "0190a000-0000-7000-8000-0000000000d1"


def test_plan_kpi_with_time_gives_last_12_periods() -> None:
    q = plan_widget(
        {
            "id": "k",
            "type": "kpi",
            "dataset_id": DS,
            "measure": "Total",
            "time_field": "d",
            "grain": "month",
        },
        [],
    )
    assert q is not None
    assert (q.measures, q.dimensions, q.sort, q.limit) == (
        ["Total"],
        [DimensionRef("d", "month")],
        [("d (month)", "desc")],
        12,
    )


def test_plan_kpi_without_time_is_a_single_value() -> None:
    q = plan_widget({"id": "k", "type": "kpi", "dataset_id": DS, "measure": "Total"}, [])
    assert q is not None and q.dimensions == [] and q.measures == ["Total"]


def test_plan_bar_line_table() -> None:
    bar = plan_widget(
        {
            "id": "b",
            "type": "bar",
            "dataset_id": DS,
            "measures": ["Deals"],
            "dimension": "unit_type",
            "sort": {"by": "Deals", "direction": "desc"},
            "limit": 5,
        },
        [],
    )
    assert bar is not None and (bar.dimensions, bar.sort, bar.limit) == (
        [DimensionRef("unit_type", None)],
        [("Deals", "desc")],
        5,
    )
    line = plan_widget(
        {
            "id": "l",
            "type": "line",
            "dataset_id": DS,
            "measures": ["Total"],
            "time_field": "d",
            "grain": "quarter",
        },
        [],
    )
    assert line is not None and line.sort == [("d (quarter)", "desc")]
    table = plan_widget(
        {
            "id": "t",
            "type": "table",
            "dataset_id": DS,
            "measures": ["Deals"],
            "dimensions": ["a", "b"],
            "limit": 20,
        },
        [],
    )
    assert (
        table is not None
        and [d.field for d in table.dimensions] == ["a", "b"]
        and table.limit == 20
    )


def test_text_and_filter_widgets_have_no_query() -> None:
    assert plan_widget({"id": "x", "type": "text", "markdown": "hi"}, []) is None
    assert (
        plan_widget(
            {"id": "f", "type": "filter", "dataset_id": DS, "field": "a", "control": "dropdown"}, []
        )
        is None
    )


def test_incomplete_widget_says_what_is_missing() -> None:
    with pytest.raises(WidgetIncomplete, match="measure"):
        plan_widget({"id": "k", "type": "kpi", "dataset_id": DS, "measure": ""}, [])


def test_filters_apply_only_to_the_same_dataset() -> None:
    filters = [
        FilterValue(dataset_id=DS, field="unit_type", values=["Villa"]),
        FilterValue(dataset_id="other", field="x", values=["y"]),
        FilterValue(dataset_id=DS, field="d", start="2025-01-01", end="2025-12-31"),
        FilterValue(dataset_id=DS, field="d2", start="2025-01-01"),
    ]
    q = plan_widget({"id": "k", "type": "kpi", "dataset_id": DS, "measure": "Total"}, filters)
    assert q is not None
    assert q.filters == [
        Filter("unit_type", "in", ["Villa"]),
        Filter("d", "between", ["2025-01-01", "2025-12-31"]),
        Filter("d2", "gte", ["2025-01-01"]),
    ]


# --- data endpoint -----------------------------------------------------------


async def make_dataset(session: AsyncSession, ws: str, tmp: Path) -> str:
    alice = (await session.scalars(select(User).where(User.oidc_sub == "alice"))).one()
    ds = Dataset(workspace_id=ws, name="Sales", created_by=alice.id)
    session.add(ds)
    await session.flush()
    df = pl.DataFrame(
        {
            "unit_type": ["Villa", "Villa", "Apartment"],
            "price": [100.0, 200.0, 50.0],
            "d": ["2025-01-15", "2025-02-15", "2025-02-20"],
        }
    ).with_columns(pl.col("d").str.to_date())
    path = tmp / "sales.parquet"
    df.write_parquet(path)
    snap = Snapshot(
        dataset_id=ds.id, workspace_id=ws, path=str(path), source_sha256="0" * 64, row_count=3
    )
    session.add(snap)
    await session.flush()
    for i, (name, t) in enumerate([("unit_type", "string"), ("price", "decimal"), ("d", "date")]):
        session.add(
            SnapshotColumn(snapshot_id=snap.id, position=i, name=name, original_name=name, type=t)
        )
    ds.current_snapshot_id = snap.id
    await session.flush()
    return str(ds.id)


@pytest.fixture
async def setup(client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path) -> dict[str, Any]:
    ws = (await client.post("/workspaces", json={"name": "Acme"}, headers=auth())).json()["id"]
    ds = await make_dataset(session, ws, tmp_path)
    await client.post(
        f"/workspaces/{ws}/measures",
        json={"dataset_id": ds, "name": "Total", "formula": "SUM([price])"},
        headers=auth(),
    )
    d = (
        await client.post(f"/workspaces/{ws}/dashboards", json={"name": "S"}, headers=auth())
    ).json()
    spec = copy.deepcopy(d["spec"])
    page = spec["pages"][0]
    page["widgets"] = [
        {
            "id": "k1",
            "type": "kpi",
            "dataset_id": ds,
            "measure": "Total",
            "time_field": "d",
            "grain": "month",
        },
        {
            "id": "b1",
            "type": "bar",
            "dataset_id": ds,
            "measures": ["Total"],
            "dimension": "unit_type",
        },
        {"id": "gone", "type": "kpi", "dataset_id": ds, "measure": "Deleted measure"},
        {"id": "x1", "type": "text", "markdown": "hi"},
        {
            "id": "f1",
            "type": "filter",
            "dataset_id": ds,
            "field": "unit_type",
            "control": "dropdown",
            "multiple": True,
        },
        {"id": "f2", "type": "filter", "dataset_id": ds, "field": "d", "control": "date_range"},
    ]
    saved = await client.put(
        f"/workspaces/{ws}/dashboards/{d['id']}/spec",
        json={"spec": spec, "revision": 1},
        headers=auth(),
    )
    assert saved.status_code == 200, saved.text
    return {"ws": ws, "ds": ds, "id": d["id"], "page": page["id"]}


async def data(
    client: httpx.AsyncClient,
    s: dict[str, Any],
    filters: dict[str, Any] | None = None,
    token: str = "token-alice",
) -> httpx.Response:
    return await client.post(
        f"/workspaces/{s['ws']}/dashboards/{s['id']}/data",
        json={"page_id": s["page"], "filters": filters or {}},
        headers=auth(token),
    )


async def test_data_for_each_widget_with_per_widget_errors(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    body = (await data(client, setup)).json()["widgets"]
    assert body["k1"]["rows"] == [["2025-02-01", 250.0], ["2025-01-01", 100.0]]
    assert sorted(body["b1"]["rows"]) == [["Apartment", 50.0], ["Villa", 300.0]]
    assert "Deleted measure" in body["gone"]["error"]
    assert "x1" not in body and "f1" not in body


async def test_filters_change_the_numbers(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    body = (
        await data(
            client,
            setup,
            {"f1": {"values": ["Villa"]}, "f2": {"from": "2025-02-01", "to": "2025-02-28"}},
        )
    ).json()["widgets"]
    assert body["k1"]["rows"] == [["2025-02-01", 200.0]]
    assert body["b1"]["rows"] == [["Villa", 200.0]]


async def test_no_matches_gives_empty_rows(
    client: httpx.AsyncClient, setup: dict[str, Any]
) -> None:
    body = (await data(client, setup, {"f1": {"values": ["Penthouse"]}})).json()["widgets"]
    assert body["b1"]["rows"] == []


async def test_unknown_page_is_404(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    response = await client.post(
        f"/workspaces/{setup['ws']}/dashboards/{setup['id']}/data",
        json={"page_id": "nope", "filters": {}},
        headers=auth(),
    )
    assert response.status_code == 404


async def test_filter_options(client: httpx.AsyncClient, setup: dict[str, Any]) -> None:
    base = f"/workspaces/{setup['ws']}/dashboards/{setup['id']}/filters"
    dropdown = (await client.post(f"{base}/f1/options", headers=auth())).json()
    assert dropdown == {"values": ["Apartment", "Villa"]}
    dates = (await client.post(f"{base}/f2/options", headers=auth())).json()
    assert dates == {"min": "2025-01-15", "max": "2025-02-20"}
    assert (await client.post(f"{base}/k1/options", headers=auth())).status_code == 404


async def test_viewer_cannot_load_builder_data(
    client: httpx.AsyncClient, setup: dict[str, Any], session: AsyncSession
) -> None:
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=setup["ws"], role=Role.VIEWER))
    await session.flush()
    assert (await data(client, setup, token="token-bob")).status_code == 403


# --- M1.4 review fixes -------------------------------------------------------


def test_bar_without_sort_is_largest_first() -> None:
    """I5: a limit without an order would return arbitrary rows."""
    q = plan_widget(
        {
            "id": "b",
            "type": "bar",
            "dataset_id": DS,
            "measures": ["Deals"],
            "dimension": "t",
            "limit": 5,
        },
        [],
    )
    assert q is not None and q.sort == [("Deals", "desc")]


def test_table_without_sort_has_a_default_order() -> None:
    q = plan_widget(
        {"id": "t", "type": "table", "dataset_id": DS, "measures": [], "dimensions": ["a"]}, []
    )
    assert q is not None and q.sort == [("a", "asc")]
    q = plan_widget(
        {"id": "t", "type": "table", "dataset_id": DS, "measures": ["Deals"], "dimensions": ["a"]},
        [],
    )
    assert q is not None and q.sort == [("Deals", "desc")]


def test_line_keeps_the_latest_periods_in_order() -> None:
    from storey_api.widgets import postprocess

    q = plan_widget(
        {
            "id": "l",
            "type": "line",
            "dataset_id": DS,
            "measures": ["T"],
            "time_field": "d",
            "grain": "day",
        },
        [],
    )
    assert q is not None and q.sort == [("d (day)", "desc")]
    widget = {"type": "line"}
    assert postprocess(widget, [["2025-01-03", 3], ["2025-01-02", 2]]) == [
        ["2025-01-02", 2],
        ["2025-01-03", 3],
    ]


async def test_data_endpoint_runs_at_most_four_queries_at_once(
    client: httpx.AsyncClient, setup: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """I4: waiting happens on the event loop, not in threads."""
    import threading
    import time as _time

    from storey_semantic.executor import Executor

    original = Executor.run
    active = peak = 0
    lock = threading.Lock()

    def slow_run(self: Executor, sql: str, *args: Any, **kwargs: Any) -> Any:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        _time.sleep(0.05)
        try:
            return original(self, sql, *args, **kwargs)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(Executor, "run", slow_run)
    spec = (
        await client.get(f"/workspaces/{setup['ws']}/dashboards/{setup['id']}", headers=auth())
    ).json()
    page = spec["spec"]["pages"][0]
    page["widgets"] = [
        {"id": f"k{i}", "type": "kpi", "dataset_id": setup["ds"], "measure": "Total"}
        for i in range(12)
    ]
    saved = await client.put(
        f"/workspaces/{setup['ws']}/dashboards/{setup['id']}/spec",
        json={"spec": spec["spec"], "revision": spec["revision"]},
        headers=auth(),
    )
    assert saved.status_code == 200
    body = (await data(client, setup)).json()["widgets"]
    assert len(body) == 12
    assert peak <= 4
