import csv
import hashlib
from pathlib import Path

import openpyxl
import pytest
from generate import SEED, generate

ROWS = {"projects": 40, "listings": 3000, "transactions": 20000, "leads": 5000}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def out(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    return generate(SEED, tmp_path_factory.mktemp("a"))


def test_same_seed_gives_identical_files(
    out: dict[str, Path], tmp_path_factory: pytest.TempPathFactory
) -> None:
    again = generate(SEED, tmp_path_factory.mktemp("b"))
    assert out.keys() == again.keys()
    for name in out:
        assert sha256(out[name]) == sha256(again[name]), name


def test_different_seed_gives_different_data(
    out: dict[str, Path], tmp_path_factory: pytest.TempPathFactory
) -> None:
    other = generate(SEED + 1, tmp_path_factory.mktemp("c"))
    assert sha256(out["transactions"]) != sha256(other["transactions"])


def test_seed_is_fixed() -> None:
    assert SEED == 20261129


@pytest.mark.parametrize(("name", "count"), ROWS.items())
def test_row_counts(out: dict[str, Path], name: str, count: int) -> None:
    assert len(read(out[name])) == count


def test_contacts_are_obviously_synthetic(out: dict[str, Path]) -> None:
    for lead in read(out["leads"]):
        assert lead["email"].endswith("@example.com")
        assert lead["phone"].startswith("+971 50 000 ")
        assert len(lead["phone"].removeprefix("+971 50 000 ")) == 4


def test_foreign_keys_resolve(out: dict[str, Path]) -> None:
    project_ids = {p["project_id"] for p in read(out["projects"])}
    for table in ("listings", "transactions", "leads"):
        assert {r["project_id"] for r in read(out[table])} <= project_ids, table


def test_ids_unique(out: dict[str, Path]) -> None:
    for table, key in [
        ("projects", "project_id"),
        ("listings", "listing_id"),
        ("transactions", "txn_id"),
        ("leads", "lead_id"),
    ]:
        ids = [r[key] for r in read(out[table])]
        assert len(ids) == len(set(ids)), table


def test_prices_and_areas_positive(out: dict[str, Path]) -> None:
    for t in read(out["transactions"]):
        assert int(t["price_aed"]) > 0
        assert int(t["area_sqft"]) > 0
    for listing in read(out["listings"]):
        assert int(listing["asking_price_aed"]) > 0


def test_transaction_dates_in_range(out: dict[str, Path]) -> None:
    dates = [t["txn_date"] for t in read(out["transactions"])]
    assert min(dates) >= "2023-01-01"
    assert max(dates) <= "2026-10-31"


def test_transactions_not_before_project_launch(out: dict[str, Path]) -> None:
    launch = {p["project_id"]: p["launch_date"] for p in read(out["projects"])}
    for t in read(out["transactions"]):
        assert t["txn_date"] >= launch[t["project_id"]]


def test_workbook_has_one_sheet_per_table(out: dict[str, Path]) -> None:
    wb = openpyxl.load_workbook(out["workbook"], read_only=True)
    assert wb.sheetnames == ["Projects", "Listings", "Transactions", "Leads"]
    sheet = wb["Transactions"]
    assert sheet.max_row == ROWS["transactions"] + 1  # header row
    header = next(sheet.iter_rows(max_row=1, values_only=True))
    assert header[0] == "txn_id"


def test_edge_case_workbook_is_reproducible(
    out: dict[str, Path], tmp_path_factory: pytest.TempPathFactory
) -> None:
    again = generate(SEED, tmp_path_factory.mktemp("edge"))
    assert sha256(out["edge_workbook"]) == sha256(again["edge_workbook"])


def test_edge_case_workbook_has_the_tricky_sheets(out: dict[str, Path]) -> None:
    wb = openpyxl.load_workbook(out["edge_workbook"])
    assert wb.sheetnames == ["Sales report", "Dates as numbers", "Mixed"]
    sales = wb["Sales report"]
    assert any(str(r) == "B3:C3" for r in sales.merged_cells.ranges)  # Q1 band
    assert any(str(c.value).lower().startswith("total") for c in sales["A"] if c.value is not None)
    dates = wb["Dates as numbers"]
    assert isinstance(dates["B2"].value, int)
    assert dates["B2"].number_format == "General"


def test_showcase_covers_every_column_type_and_dimension_kind(out: dict[str, Path]) -> None:
    deals = read(out["showcase"])
    assert len(deals) == 6000
    cols = set(deals[0])
    # geography hierarchy, property hierarchy, time, people, money, flags, text
    for c in [
        "emirate",
        "community",
        "building",
        "latitude",
        "longitude",
        "segment",
        "property_type",
        "deal_date",
        "closed_at",
        "price_aed",
        "commission_pct",
        "furnished",
        "off_plan",
        "buyer_email",
        "buyer_phone",
        "agent_name",
        "notes",
    ]:
        assert c in cols, c
    assert {d["furnished"] for d in deals} == {"true", "false"}
    assert any(d["plot_sqft"] == "" for d in deals) and any(d["plot_sqft"] for d in deals)
    assert any(d["mortgage_ltv"] == "" for d in deals)  # cash deals have no loan
    assert all(d["buyer_email"].endswith("@example.com") for d in deals)
    assert all(d["buyer_phone"].startswith("+971 50 000 ") for d in deals)
    assert any(any("؀" <= ch <= "ۿ" for ch in d["notes"]) for d in deals)  # Arabic
    nat: dict[str, int] = {}
    for d in deals:
        nat[d["buyer_nationality"]] = nat.get(d["buyer_nationality"], 0) + 1
    assert min(nat.values()) < 5 <= max(nat.values())  # small groups to see suppression
    communities = read(out["showcase_communities"])
    assert {c["community"] for c in communities} == {d["community"] for d in deals}
    wb = openpyxl.load_workbook(out["showcase_workbook"], read_only=True)
    assert wb.sheetnames == ["Deals", "Communities", "Agents"]
