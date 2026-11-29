from pathlib import Path

import polars as pl
import pytest

from storey_ingest.detect import detect_format
from storey_ingest.propose import propose
from storey_ingest.schema import IngestError

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "real-estate" / "data"


def write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_sample_transactions_csv() -> None:
    path = SAMPLES / "transactions.csv"
    [table] = propose(path, detect_format(path, "transactions.csv"))
    assert table.row_count == 20000
    types = {c.name: c.type for c in table.columns}
    assert len(types) == 9
    assert types["price_aed"] == "integer"
    assert types["txn_date"] == "date"
    assert types["txn_id"] == "string"
    assert len(table.columns[0].sample) == 5
    assert all(v and v.startswith("T") for v in table.columns[0].sample)


def test_csv_with_bom_and_duplicate_headers(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", "﻿Name,name,,Price\nA,B,C,1\nD,E,F,2\n".encode())
    [table] = propose(path, detect_format(path, "a.csv"))
    assert [c.name for c in table.columns] == ["Name", "name_2", "column_3", "Price"]
    assert [c.original_name for c in table.columns] == ["Name", "name", "", "Price"]
    assert table.row_count == 2


def test_tsv(tmp_path: Path) -> None:
    path = write(tmp_path, "a.tsv", b"city\tunits\nDubai\t5\nAbu Dhabi\t7\n")
    assert detect_format(path, "a.tsv") == "tsv"
    [table] = propose(path, "tsv")
    assert [(c.name, c.type) for c in table.columns] == [("city", "string"), ("units", "integer")]


def test_cp1252_fallback_warns(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", "name,price\nCaf\xe9,5\n".encode("cp1252"))
    [table] = propose(path, "csv")
    assert table.columns[0].sample[0] == "Café"
    assert any("Windows-1252" in w for w in table.warnings)


def test_parquet(tmp_path: Path) -> None:
    path = tmp_path / "a.parquet"
    pl.DataFrame({"id": [1, 2], "when": ["2026-01-01", "2026-01-02"]}).with_columns(
        pl.col("when").str.to_date()
    ).write_parquet(path)
    assert detect_format(path, "a.parquet") == "parquet"
    [table] = propose(path, "parquet")
    assert [(c.name, c.type) for c in table.columns] == [("id", "integer"), ("when", "date")]
    assert table.row_count == 2


def test_empty_file_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", b"")
    with pytest.raises(IngestError, match="The file is empty"):
        detect_format(path, "a.csv")


def test_header_only_csv_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", b"a,b\n")
    with pytest.raises(IngestError, match="no data rows"):
        propose(path, "csv")


def test_png_named_csv_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50)
    with pytest.raises(IngestError, match="does not match"):
        detect_format(path, "a.csv")


def test_xlsx_named_csv_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", b"PK\x03\x04" + b"\x00" * 50)
    with pytest.raises(IngestError, match="Excel"):
        detect_format(path, "a.csv")


@pytest.mark.parametrize(
    ("name", "message"),
    [("a.xls", "save it as .xlsx"), ("a.xlsm", "Macro-enabled"), ("a.pdf", "not supported")],
)
def test_unsupported_extensions(tmp_path: Path, name: str, message: str) -> None:
    path = write(tmp_path, name, b"hello")
    with pytest.raises(IngestError, match=message):
        detect_format(path, name)


def test_garbage_parquet_rejected(tmp_path: Path) -> None:
    path = write(tmp_path, "a.parquet", b"not parquet at all")
    with pytest.raises(IngestError):
        detect_format(path, "a.parquet")


def test_password_protected_xlsx_has_clear_message(tmp_path: Path) -> None:
    # Encrypted .xlsx files are OLE compound files, not zips.
    path = write(tmp_path, "secret.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100)
    with pytest.raises(IngestError, match="password-protected"):
        detect_format(path, "secret.xlsx")


def test_proposal_carries_pii_classification() -> None:
    [table] = propose(SAMPLES / "leads.csv", "csv")
    by_name = {c.name: c for c in table.columns}
    assert (by_name["email"].pii_type, by_name["email"].classification) == ("email", "confidential")
    assert by_name["full_name"].pii_type == "name"
    assert (by_name["lead_id"].pii_type, by_name["lead_id"].classification) == (None, "internal")


def test_parquet_proposal_carries_pii_classification(tmp_path: Path) -> None:
    path = tmp_path / "p.parquet"
    pl.DataFrame({"email": [f"u{i}@example.com" for i in range(20)]}).write_parquet(path)
    [table] = propose(path, "parquet")
    assert table.columns[0].pii_type == "email"
