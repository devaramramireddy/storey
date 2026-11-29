"""Find tables in Excel workbooks and propose their schemas (ING-3, ING-4).

Handles what real spreadsheets contain: title rows, merged two-row headers,
several tables on one sheet, totals rows, serial dates without a date format,
mixed-type columns, and empty rows and columns.
"""

import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from storey_ingest.infer import infer_type, safe_column_names
from storey_ingest.propose import SAMPLE_ROWS, SHOWN_SAMPLES
from storey_ingest.schema import ColumnProposal, IngestError, TableProposal
from storey_privacy.detect import detect_column

EXCEL_EPOCH = date(1899, 12, 30)
SERIAL_MIN, SERIAL_MAX = 20_000, 80_000  # 1954-10 to 2119-01
EXCEL_SERIAL = "excel-serial"
_TOTAL = re.compile(r"^(grand\s+)?(sub)?totals?\b", re.IGNORECASE)
_DATE_HEADER = re.compile(r"date|day|month|time|\bdt\b", re.IGNORECASE)
HEADER_STRING_SHARE = 0.6


def cell_text(value: Any) -> str | None:
    """Excel cell value to the text form used for inference and samples."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, datetime):
        if value.time() == time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date | time):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def serial_to_iso(value: str | None) -> str | None:
    if value is None:
        return None
    return (EXCEL_EPOCH + timedelta(days=int(float(value)))).isoformat()


def _non_empty(row: list[str | None]) -> list[str]:
    return [v for v in row if v is not None]


def _string_share(row: list[str | None]) -> float:
    values = _non_empty(row)
    if not values:
        return 0.0
    numeric = sum(1 for v in values if infer_type([v]).type != "string")
    return (len(values) - numeric) / len(values)


@dataclass
class _Table:
    header: list[str | None]
    header_rows: list[int]
    columns: list[int]  # 0-based sheet column indexes
    rows: list[int] = field(default_factory=list)  # 0-based sheet row indexes (data)
    data_string_share: float = 0.0


def _sheet_grid(ws: Any) -> list[list[str | None]]:
    grid = [[cell_text(v) for v in row] for row in ws.iter_rows(values_only=True)]
    for merged in ws.merged_cells.ranges:
        top = grid[merged.min_row - 1][merged.min_col - 1]
        for r in range(merged.min_row - 1, merged.max_row):
            for c in range(merged.min_col - 1, merged.max_col):
                if r < len(grid) and c < len(grid[r]):
                    grid[r][c] = top
    return grid


def _horizontal_merge_rows(ws: Any) -> set[int]:
    return {m.min_row - 1 for m in ws.merged_cells.ranges if m.max_col > m.min_col}


def _blocks(grid: list[list[str | None]]) -> list[list[int]]:
    blocks: list[list[int]] = []
    current: list[int] = []
    for r, row in enumerate(grid):
        if _non_empty(row):
            current.append(r)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def _span(grid: list[list[str | None]], rows: list[int]) -> list[int]:
    width = max((len(grid[r]) for r in rows), default=0)
    return [c for c in range(width) if any(c < len(grid[r]) and grid[r][c] for r in rows)]


def _tables_in_sheet(ws: Any) -> list[_Table]:
    grid = _sheet_grid(ws)
    band_rows = _horizontal_merge_rows(ws)
    tables: list[_Table] = []
    for block in _blocks(grid):
        if all(len(_non_empty(grid[r])) <= 1 for r in block):
            continue  # titles and notes
        while len(_non_empty(grid[block[0]])) <= 1:
            block = block[1:]  # leading title rows
        first = grid[block[0]]
        span = _span(grid, block)
        prev = tables[-1] if tables else None
        looks_like_header = _string_share(first) >= 0.99
        if (
            prev is not None
            and set(span) <= set(prev.columns)
            and not (looks_like_header and prev.data_string_share < 0.8)
        ):
            prev.rows.extend(block)
            continue
        if _string_share(first) < HEADER_STRING_SHARE:
            tables.append(_Table([None] * len(span), [], span, list(block)))
            continue
        header_rows = [block[0]]
        header = [first[c] if c < len(first) else None for c in span]
        if block[0] in band_rows and len(block) > 1 and _string_share(grid[block[1]]) >= 0.99:
            second = grid[block[1]]
            header_rows.append(block[1])
            combined: list[str | None] = []
            for i, c in enumerate(span):
                top, bottom = header[i], second[c] if c < len(second) else None
                if top and bottom and top != bottom:
                    combined.append(f"{top} / {bottom}")
                else:
                    combined.append(bottom or top)
            header = combined
        data = [r for r in block if r not in header_rows]
        tables.append(_Table(header, header_rows, span, data))
        tables[-1].data_string_share = sum(_string_share(grid[r]) for r in data[:50]) / max(
            1, len(data[:50])
        )
    return tables


def _proposal(
    ws_title: str, grid: list[list[str | None]], table: _Table, key: str, label: str
) -> TableProposal | None:
    rows = list(table.rows)
    excluded: list[int] = []
    while rows:
        first_value = next((v for v in grid[rows[-1]] if v), "")
        if _TOTAL.match(first_value):
            excluded.append(rows.pop())
        else:
            break
    columns = [
        c
        for i, c in enumerate(table.columns)
        if table.header[i] or any(c < len(grid[r]) and grid[r][c] for r in rows)
    ]
    if not rows or not columns:
        return None
    header = [table.header[table.columns.index(c)] for c in columns]
    names = safe_column_names(header)
    sample_rows = rows[:SAMPLE_ROWS]
    proposals: list[ColumnProposal] = []
    for name, original, c in zip(names, header, columns, strict=True):
        values = [grid[r][c] if c < len(grid[r]) else None for r in sample_rows]
        result = infer_type(values)
        fmt, warnings, sample = result.format, list(result.warnings), values[:SHOWN_SAMPLES]
        present = (
            [float(v) for v in values if v is not None]
            if result.type
            in (
                "integer",
                "decimal",
            )
            else []
        )
        if (
            present
            and _DATE_HEADER.search(original or name)
            and min(present) >= SERIAL_MIN
            and max(present) <= SERIAL_MAX
        ):
            result.type, fmt = "date", EXCEL_SERIAL
            warnings.append("Looks like Excel serial dates: converted to dates")
            sample = [serial_to_iso(v) for v in sample]
        detection = detect_column(original or name, values)
        proposals.append(
            ColumnProposal(
                name=name,
                original_name=original or "",
                type=result.type,
                nullable=any(v is None for v in values),
                sample=sample,
                warnings=warnings,
                format=fmt,
                classification=detection.level,
                pii_type=detection.pii_type,
                quasi_identifier=detection.quasi_identifier,
            )
        )
    return TableProposal(
        key=key,
        label=label,
        sheet=ws_title,
        columns=proposals,
        row_count=len(rows),
        header_rows=[r + 1 for r in table.header_rows],
        first_data_row=rows[0] + 1,
        last_data_row=rows[-1] + 1,
        column_indexes=[c + 1 for c in columns],
        excluded_rows=sorted(r + 1 for r in excluded),
    )


def propose_excel(path: Path) -> list[TableProposal]:
    try:
        wb = openpyxl.load_workbook(path, data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, OSError, ValueError) as exc:
        raise IngestError(
            "This Excel file could not be read. It may be damaged or password-protected."
        ) from exc
    proposals: list[TableProposal] = []
    for si, ws in enumerate(wb.worksheets, start=1):
        grid = _sheet_grid(ws)
        tables = _tables_in_sheet(ws)
        for ti, table in enumerate(tables, start=1):
            label = ws.title if len(tables) == 1 else f"{ws.title} (table {ti})"
            proposal = _proposal(ws.title, grid, table, f"sheet{si}-table{ti}", label)
            if proposal is not None:
                proposals.append(proposal)
    if not proposals:
        raise IngestError("No tables were found in this workbook.")
    return proposals
