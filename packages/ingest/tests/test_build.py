from datetime import date
from pathlib import Path

import polars as pl
import pytest

from storey_ingest.build import ConfirmedColumn, build_parquet
from storey_ingest.excel import propose_excel
from storey_ingest.propose import propose
from storey_ingest.schema import TableProposal

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"


def confirm_all(table: TableProposal) -> list[ConfirmedColumn]:
    return [ConfirmedColumn(c.name, c.name, c.type, True, c.format) for c in table.columns]


def test_csv_to_parquet_with_types(tmp_path: Path) -> None:
    src = SAMPLES / "transactions.csv"
    [table] = propose(src, "csv")
    out = tmp_path / "t.parquet"
    result = build_parquet(src, "csv", table, confirm_all(table), out)
    assert result.row_count == 20000
    df = pl.read_parquet(out)
    assert df.height == 20000
    assert df.schema["price_aed"] == pl.Int64
    assert df.schema["txn_date"] == pl.Date
    assert result.cast_failures == {}


def test_rename_exclude_and_retype(tmp_path: Path) -> None:
    src = tmp_path / "a.csv"
    src.write_text("Name,Price,Note\nA,1.5,x\nB,2,y\n")
    [table] = propose(src, "csv")
    cols = [
        ConfirmedColumn("Name", "name", "string", True, None),
        ConfirmedColumn("Price", "price", "decimal", True, None),
        ConfirmedColumn("Note", "Note", "string", False, None),
    ]
    out = tmp_path / "a.parquet"
    build_parquet(src, "csv", table, cols, out)
    df = pl.read_parquet(out)
    assert df.columns == ["name", "price"]
    assert df["price"].to_list() == [1.5, 2.0]


def test_cast_failures_become_null_and_are_counted(tmp_path: Path) -> None:
    src = tmp_path / "a.csv"
    src.write_text("units\n5\nseven\n\n9\n")
    [table] = propose(src, "csv")
    out = tmp_path / "a.parquet"
    cols = [ConfirmedColumn("units", "units", "integer", True, None)]
    result = build_parquet(src, "csv", table, cols, out)
    assert pl.read_parquet(out)["units"].to_list() == [5, None, 9]
    assert result.cast_failures == {"units": 1}


def test_day_first_dates_and_booleans(tmp_path: Path) -> None:
    src = tmp_path / "a.csv"
    src.write_text("d,ok\n31/01/2026,yes\n15/12/2025,No\n")
    [table] = propose(src, "csv")
    out = tmp_path / "a.parquet"
    build_parquet(src, "csv", table, confirm_all(table), out)
    df = pl.read_parquet(out)
    assert df["d"].to_list() == [date(2026, 1, 31), date(2025, 12, 15)]
    assert df["ok"].to_list() == [True, False]


def test_excel_merged_header_table_without_totals(tmp_path: Path) -> None:
    src = SAMPLES / "storey-edge-cases.xlsx"
    first = propose_excel(src)[0]
    out = tmp_path / "e.parquet"
    result = build_parquet(src, "xlsx", first, confirm_all(first), out)
    df = pl.read_parquet(out)
    assert result.row_count == 10
    assert "Total" not in df["Community"].to_list()
    assert df.schema["Q1 / Units"] == pl.Int64


def test_excel_serial_dates_become_dates(tmp_path: Path) -> None:
    src = SAMPLES / "storey-edge-cases.xlsx"
    table = next(t for t in propose_excel(src) if t.sheet == "Dates as numbers")
    out = tmp_path / "d.parquet"
    build_parquet(src, "xlsx", table, confirm_all(table), out)
    df = pl.read_parquet(out)
    assert df.schema["Deal date"] == pl.Date
    assert df["Deal date"].min() >= date(2023, 1, 1)  # type: ignore[operator]


def test_mixed_sheet_skips_blank_row_and_empty_column(tmp_path: Path) -> None:
    src = SAMPLES / "storey-edge-cases.xlsx"
    table = next(t for t in propose_excel(src) if t.sheet == "Mixed")
    out = tmp_path / "m.parquet"
    result = build_parquet(src, "xlsx", table, confirm_all(table), out)
    assert result.row_count == 20
    assert pl.read_parquet(out).columns == ["Unit", "Size", "Notes"]


def test_parquet_source_columns_selected_and_cast(tmp_path: Path) -> None:
    src = tmp_path / "s.parquet"
    pl.DataFrame({"a": [1, 2], "b": ["x", "y"]}).write_parquet(src)
    [table] = propose(src, "parquet")
    cols = [
        ConfirmedColumn("a", "amount", "decimal", True, None),
        ConfirmedColumn("b", "b", "string", False, None),
    ]
    out = tmp_path / "o.parquet"
    build_parquet(src, "parquet", table, cols, out)
    df = pl.read_parquet(out)
    assert df.columns == ["amount"]
    assert df.schema["amount"] == pl.Float64


def test_no_partial_file_left_on_failure(tmp_path: Path) -> None:
    src = tmp_path / "a.csv"
    src.write_text("a\n1\n")
    [table] = propose(src, "csv")
    out = tmp_path / "a.parquet"
    with pytest.raises(KeyError):
        build_parquet(src, "csv", table, [ConfirmedColumn("nope", "x", "string", True, None)], out)
    assert list(tmp_path.glob("*.parquet*")) == []


def test_merged_data_cells_match_the_preview(tmp_path: Path) -> None:
    """Review #4: merged cells are filled the same way in preview and snapshot."""
    import openpyxl

    src = tmp_path / "merged.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.worksheets[0]
    ws.append(["Community", "Units"])
    for community, units in [("Marina", 1), (None, 2), (None, 3), ("JVC", 4)]:
        ws.append([community, units])
    ws.merge_cells("A2:A4")
    wb.save(src)
    [table] = propose_excel(src)
    assert table.columns[0].sample[:4] == ["Marina", "Marina", "Marina", "JVC"]
    out = tmp_path / "m.parquet"
    build_parquet(src, "xlsx", table, confirm_all(table), out)
    assert pl.read_parquet(out)["Community"].to_list() == ["Marina", "Marina", "Marina", "JVC"]


def test_note_row_between_blocks_is_not_data(tmp_path: Path) -> None:
    """Review #4: a single-cell note row skipped by the proposal is skipped by the build."""
    import openpyxl

    src = tmp_path / "notes.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.worksheets[0]
    ws.append(["Community", "Units"])
    ws.append(["Marina", 1])
    ws.append(["JVC", 2])
    ws.append([])
    ws.append(["Q2 2026"])
    ws.append(["Downtown", 3])
    ws.append(["Arabian Ranches", 4])
    wb.save(src)
    [table] = propose_excel(src)
    out = tmp_path / "n.parquet"
    result = build_parquet(src, "xlsx", table, confirm_all(table), out)
    assert result.row_count == table.row_count == 4
    assert "Q2 2026" not in pl.read_parquet(out)["Community"].to_list()


def test_short_first_csv_row_builds(tmp_path: Path) -> None:
    """Review #5: a short first data row must not break the build."""
    src = tmp_path / "short.csv"
    src.write_text("A,B,C\n1,2\n3,4,5\n")
    [table] = propose(src, "csv")
    out = tmp_path / "s.parquet"
    result = build_parquet(src, "csv", table, confirm_all(table), out)
    assert result.row_count == 2
    assert pl.read_parquet(out)["C"].to_list() == [None, 5]


def test_long_csv_header_truncated_and_builds(tmp_path: Path) -> None:
    """Review #2a: 300-character headers are cut to 255 for display."""
    src = tmp_path / "long.csv"
    src.write_text("h" * 300 + ",b\nx,y\n")
    [table] = propose(src, "csv")
    assert len(table.columns[0].original_name) == 255
