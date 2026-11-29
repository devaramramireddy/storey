from pathlib import Path

import openpyxl
import pytest

from storey_ingest.excel import propose_excel
from storey_ingest.schema import IngestError, TableProposal

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"


@pytest.fixture(scope="module")
def edge() -> list[TableProposal]:
    return propose_excel(SAMPLES / "storey-edge-cases.xlsx")


def by_sheet(tables: list[TableProposal], sheet: str) -> list[TableProposal]:
    return [t for t in tables if t.sheet == sheet]


def test_two_tables_found_on_sales_sheet(edge: list[TableProposal]) -> None:
    assert len(by_sheet(edge, "Sales report")) == 2


def test_merged_two_row_header_is_combined(edge: list[TableProposal]) -> None:
    first = by_sheet(edge, "Sales report")[0]
    names = [c.name for c in first.columns]
    assert names == [
        "Community",
        "Q1 / Units",
        "Q1 / Revenue (AED)",
        "Q2 / Units",
        "Q2 / Revenue (AED)",
    ]
    assert first.row_count == 10
    assert [c.type for c in first.columns][1:] == ["integer"] * 4


def test_title_row_skipped_and_totals_excluded(edge: list[TableProposal]) -> None:
    first, second = by_sheet(edge, "Sales report")
    assert first.excluded_rows  # the "Total" row
    assert all("Total" not in (c.sample[0] or "") for c in first.columns[:1])
    assert [c.name for c in second.columns] == ["Agent", "Deals", "Commission (AED)"]
    assert second.row_count == 8
    assert second.excluded_rows  # "Grand total"


def test_serial_dates_without_format_proposed_as_dates(edge: list[TableProposal]) -> None:
    [table] = by_sheet(edge, "Dates as numbers")
    deal_date = next(c for c in table.columns if c.name == "Deal date")
    assert deal_date.type == "date"
    assert any("serial dates" in w for w in deal_date.warnings)
    assert deal_date.sample[0] is not None and deal_date.sample[0].startswith("20")


def test_mixed_sheet_one_table_without_empty_columns(edge: list[TableProposal]) -> None:
    [table] = by_sheet(edge, "Mixed")
    assert [c.name for c in table.columns] == ["Unit", "Size", "Notes"]
    assert table.row_count == 20  # the blank row inside the table is skipped
    size = table.columns[1]
    assert size.type == "string"
    assert "Mixed numbers and text: kept as text" in size.warnings


def test_clean_workbook_has_four_tables() -> None:
    tables = propose_excel(SAMPLES / "storey-sample.xlsx")
    assert [(t.sheet, t.row_count) for t in tables] == [
        ("Projects", 40),
        ("Listings", 3000),
        ("Transactions", 20000),
        ("Leads", 5000),
    ]
    tx = tables[2]
    assert {c.name: c.type for c in tx.columns}["price_aed"] == "integer"


def test_table_keys_are_unique_and_stable(edge: list[TableProposal]) -> None:
    keys = [t.key for t in edge]
    assert len(keys) == len(set(keys))
    assert keys == [t.key for t in propose_excel(SAMPLES / "storey-edge-cases.xlsx")]


def test_corrupt_xlsx_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bad.xlsx"
    path.write_bytes(b"PK\x03\x04garbage")
    with pytest.raises(IngestError, match="could not be read"):
        propose_excel(path)


def test_workbook_with_no_tables_rejected(tmp_path: Path) -> None:
    path = tmp_path / "empty.xlsx"
    wb = openpyxl.Workbook()
    wb.worksheets[0]["A1"] = "Just a title"
    wb.save(path)
    with pytest.raises(IngestError, match="No tables"):
        propose_excel(path)


def test_excel_proposal_carries_quasi_identifier() -> None:
    tables = propose_excel(SAMPLES / "storey-sample.xlsx")
    tx = next(t for t in tables if t.sheet == "Transactions")
    nationality = next(c for c in tx.columns if c.name == "buyer_nationality")
    assert nationality.quasi_identifier is True
    leads = next(t for t in tables if t.sheet == "Leads")
    assert next(c for c in leads.columns if c.name == "phone").pii_type == "phone"


def test_inflated_sheet_dimensions_are_cheap(tmp_path: Path) -> None:
    """Review C1: one far-away cell must not make us allocate a dense grid."""
    import time

    path = tmp_path / "inflated.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.worksheets[0]
    ws.append(["city", "units"])
    ws.append(["Dubai", 5])
    ws.cell(row=200_000, column=2000, value="x")
    wb.save(path)
    started = time.monotonic()
    tables = propose_excel(path)
    assert time.monotonic() - started < 10
    assert [c.name for c in tables[0].columns] == ["city", "units"]
    assert tables[0].row_count == 1


def test_too_many_cells_rejected_with_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import storey_ingest.excel as excel

    monkeypatch.setattr(excel, "MAX_CELLS", 10)
    path = tmp_path / "big.xlsx"
    wb = openpyxl.Workbook()
    for i in range(10):
        wb.worksheets[0].append([f"a{i}", i])
    wb.save(path)
    with pytest.raises(IngestError, match="save the sheet you need as CSV"):
        propose_excel(path)


def test_long_header_kept_within_255_characters(tmp_path: Path) -> None:
    path = tmp_path / "long.xlsx"
    wb = openpyxl.Workbook()
    wb.worksheets[0].append(["h" * 300, "b"])
    wb.worksheets[0].append(["x", "y"])
    wb.save(path)
    [table] = propose_excel(path)
    assert len(table.columns[0].original_name) == 255
