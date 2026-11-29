"""Schema proposals for each supported format."""

import csv
from collections.abc import Iterator, Sequence
from pathlib import Path

import polars as pl

from storey_ingest.infer import infer_type, safe_column_names
from storey_ingest.schema import ColumnProposal, ColumnType, FileFormat, IngestError, TableProposal
from storey_privacy.detect import detect_column

SAMPLE_ROWS = 10_000
SHOWN_SAMPLES = 5
DETECTION_ROWS = 1000
CP1252_WARNING = "The file is not UTF-8; read it as Windows-1252. Check accented characters."


def text_encoding(path: Path) -> str:
    """utf-8-sig if the whole file decodes as UTF-8, else cp1252."""
    try:
        with path.open(encoding="utf-8-sig") as f:
            for _ in iter(lambda: f.read(1 << 20), ""):
                pass
    except UnicodeDecodeError:
        return "cp1252"
    return "utf-8-sig"


def iter_delimited(path: Path, sep: str, encoding: str) -> Iterator[list[str]]:
    with path.open(encoding=encoding, newline="") as f:
        yield from csv.reader(f, delimiter=sep)


def columns_from_rows(
    header: Sequence[str | None], rows: Sequence[Sequence[str | None]]
) -> list[ColumnProposal]:
    names = safe_column_names(header)
    columns = []
    for i, name in enumerate(names):
        values = [row[i] if i < len(row) else None for row in rows]
        result = infer_type(values)
        original = (header[i] or "").strip()[:255]
        detection = detect_column(original or name, values)
        columns.append(
            ColumnProposal(
                name=name,
                original_name=original,
                type=result.type,
                nullable=any(v is None or v.strip() == "" for v in values),
                sample=[v if v not in ("",) else None for v in values[:SHOWN_SAMPLES]],
                warnings=result.warnings,
                format=result.format,
                classification=detection.level,
                pii_type=detection.pii_type,
                quasi_identifier=detection.quasi_identifier,
            )
        )
    return columns


def propose_delimited(path: Path, sep: str) -> TableProposal:
    encoding = text_encoding(path)
    rows_iter = iter_delimited(path, sep, encoding)
    header: list[str | None] = list(next(rows_iter, []))
    sample: list[list[str | None]] = []
    count = 0
    for row in rows_iter:
        if not any(cell.strip() for cell in row):
            continue
        if count < SAMPLE_ROWS:
            sample.append(list(row))
        count += 1
    if not header or count == 0:
        raise IngestError("The file has a header but no data rows.")
    return TableProposal(
        key="main",
        label="Data",
        sheet=None,
        columns=columns_from_rows(header, sample),
        row_count=count,
        warnings=[CP1252_WARNING] if encoding == "cp1252" else [],
    )


_PARQUET_TYPES: list[tuple[type[pl.DataType], ColumnType]] = [
    (pl.Boolean, "boolean"),
    (pl.Datetime, "datetime"),
    (pl.Date, "date"),
]


def _parquet_type(dtype: pl.DataType) -> ColumnType:
    if dtype.is_integer():
        return "integer"
    if dtype.is_float() or dtype.is_decimal():
        return "decimal"
    for cls, name in _PARQUET_TYPES:
        if isinstance(dtype, cls):
            return name
    return "string"


def propose_parquet(path: Path) -> TableProposal:
    try:
        schema = pl.read_parquet_schema(path)
        row_count = pl.scan_parquet(path).select(pl.len()).collect().item()
        head = pl.read_parquet(path, n_rows=DETECTION_ROWS)
    except Exception as exc:  # polars raises several error types for corrupt files
        raise IngestError("This Parquet file could not be read. It may be damaged.") from exc
    if row_count == 0:
        raise IngestError("The file has a header but no data rows.")
    raw = list(schema)
    names = safe_column_names(raw)
    columns = []
    for raw_name, name in zip(raw, names, strict=True):
        values = [None if v is None else str(v) for v in head.get_column(raw_name).to_list()]
        detection = detect_column(raw_name, values)
        columns.append(
            ColumnProposal(
                name=name,
                original_name=raw_name[:255],
                type=_parquet_type(schema[raw_name]),
                nullable=True,
                sample=values[:SHOWN_SAMPLES],
                classification=detection.level,
                pii_type=detection.pii_type,
                quasi_identifier=detection.quasi_identifier,
            )
        )
    return TableProposal("main", "Data", None, columns, int(row_count))


def propose(path: Path, fmt: FileFormat) -> list[TableProposal]:
    if fmt == "csv":
        return [propose_delimited(path, ",")]
    if fmt == "tsv":
        return [propose_delimited(path, "\t")]
    if fmt == "parquet":
        return [propose_parquet(path)]
    from storey_ingest.excel import propose_excel

    return propose_excel(path)
