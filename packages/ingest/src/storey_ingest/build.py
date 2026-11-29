"""Build an immutable Parquet snapshot from a confirmed table proposal (ING-2)."""

import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import openpyxl
import polars as pl

from storey_ingest.excel import EXCEL_SERIAL, cell_text
from storey_ingest.propose import iter_delimited, text_encoding
from storey_ingest.schema import ColumnType, FileFormat, TableProposal

_DTYPES: dict[ColumnType, type[pl.DataType]] = {
    "string": pl.String,
    "integer": pl.Int64,
    "decimal": pl.Float64,
    "boolean": pl.Boolean,
    "date": pl.Date,
    "datetime": pl.Datetime,
}
_BOOLS = {"true": True, "yes": True, "false": False, "no": False}


@dataclass
class ConfirmedColumn:
    source: str  # proposal column name
    name: str  # final column name
    type: ColumnType
    include: bool
    format: str | None = None


@dataclass
class BuildResult:
    row_count: int
    cast_failures: dict[str, int] = field(default_factory=dict)


def _text_frame_delimited(path: Path, sep: str, positions: list[int]) -> pl.DataFrame:
    encoding = text_encoding(path)
    if encoding == "utf-8-sig":
        df = pl.read_csv(
            path,
            separator=sep,
            has_header=False,
            skip_rows=1,
            infer_schema=False,
            truncate_ragged_lines=True,
        )
        df = df.select([pl.col(f"column_{p}") for p in positions])
        return df.rename({f"column_{p}": f"c{p}" for p in positions})
    rows = iter_delimited(path, sep, encoding)
    next(rows, None)
    data = [[row[p] if p < len(row) else None for p in positions] for row in rows]
    return pl.DataFrame(data, schema=[f"c{p}" for p in positions], orient="row")


def _text_frame_excel(path: Path, table: TableProposal, positions: list[int]) -> pl.DataFrame:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        ws = wb[table.sheet or ""]
        columns = [table.column_indexes[p] - 1 for p in positions]
        excluded = set(table.excluded_rows)
        data = []
        for r, row in enumerate(
            ws.iter_rows(
                min_row=table.first_data_row, max_row=table.last_data_row, values_only=True
            ),
            start=table.first_data_row,
        ):
            if r in excluded:
                continue
            data.append([cell_text(row[c]) if c < len(row) else None for c in columns])
    finally:
        wb.close()
    return pl.DataFrame(data, schema=[f"c{p}" for p in positions], orient="row")


def _cast_text(col: str, typ: ColumnType, fmt: str | None) -> pl.Expr:
    s = pl.col(col).str.strip_chars()
    s = pl.when(s == "").then(None).otherwise(s)
    if typ == "integer":
        return s.cast(pl.Int64, strict=False)
    if typ == "decimal":
        return s.cast(pl.Float64, strict=False)
    if typ == "boolean":
        return s.str.to_lowercase().replace_strict(_BOOLS, default=None, return_dtype=pl.Boolean)
    if typ == "date" and fmt == EXCEL_SERIAL:
        days = s.cast(pl.Float64, strict=False).cast(pl.Int64)
        return pl.lit(date(1899, 12, 30)) + pl.duration(days=days)
    if typ == "date":
        return s.str.to_date(fmt, strict=False)
    if typ == "datetime":
        return s.str.replace("T", " ", literal=True).str.to_datetime(strict=False)
    return s


def build_parquet(
    source: Path,
    fmt: FileFormat,
    table: TableProposal,
    confirmed: list[ConfirmedColumn],
    out: Path,
) -> BuildResult:
    index = {c.name: i for i, c in enumerate(table.columns)}
    chosen = [c for c in confirmed if c.include]
    positions = [index[c.source] for c in chosen]  # KeyError for unknown columns

    if fmt == "parquet":
        originals = [table.columns[p].original_name for p in positions]
        raw = pl.read_parquet(source, columns=originals)
        df = raw.select(
            pl.col(o).cast(_DTYPES[c.type], strict=False).alias(c.name)
            for o, c in zip(originals, chosen, strict=True)
        )
        failures = {
            c.name: int((raw[o].is_not_null() & df[c.name].is_null()).sum())
            for o, c in zip(originals, chosen, strict=True)
        }
    else:
        if fmt == "xlsx":
            text = _text_frame_excel(source, table, positions)
        else:
            text = _text_frame_delimited(source, "\t" if fmt == "tsv" else ",", positions)
        names = [f"c{p}" for p in positions]
        blank = pl.all_horizontal(
            pl.col(n).is_null() | (pl.col(n).str.strip_chars() == "") for n in names
        )
        text = text.filter(~blank)
        df = text.select(
            _cast_text(f"c{p}", c.type, c.format).alias(c.name)
            for p, c in zip(positions, chosen, strict=True)
        )
        failures = {
            c.name: int(
                (
                    text[f"c{p}"].is_not_null()
                    & (text[f"c{p}"].str.strip_chars() != "")
                    & df[c.name].is_null()
                ).sum()
            )
            for p, c in zip(positions, chosen, strict=True)
        }

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out.parent, prefix=".partial-", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        df.write_parquet(tmp_path, compression="zstd")
        tmp_path.replace(out)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return BuildResult(df.height, {k: v for k, v in failures.items() if v})
