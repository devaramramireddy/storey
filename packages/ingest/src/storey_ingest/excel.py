"""Find tables in Excel workbooks and propose their schemas (ING-3, ING-4).

Handles what real spreadsheets contain: title rows, merged two-row headers,
several tables on one sheet, totals rows, serial dates without a date format,
mixed-type columns, and empty rows and columns.

Sheets are held as sparse grids (only non-empty cells), so a single far-away
cell can't make us allocate billions of empty cells.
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
MAX_CELLS = 5_000_000  # non-empty cells across the workbook
MAX_SHEET_XML = 600 * 1024 * 1024  # uncompressed worksheet XML, checked before loading
MAX_MERGE_FILL = 100_000  # cells filled per merged range
MAX_NAME = 255
_TOTAL = re.compile(r"^(grand\s+)?(sub)?totals?\b", re.IGNORECASE)
_DATE_HEADER = re.compile(r"date|day|month|time|\bdt\b", re.IGNORECASE)
HEADER_STRING_SHARE = 0.6
TOO_BIG = (
    "This workbook is too large to read here. Please save the sheet you need as CSV "
    "and upload that instead."
)

Row = dict[int, str]  # 0-based column -> text
Grid = dict[int, Row]  # 0-based row -> row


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


def _string_share(row: Row) -> float:
    values = list(row.values())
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


def _check_size(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as z:
            size = sum(i.file_size for i in z.infolist() if i.filename.startswith("xl/worksheets/"))
    except zipfile.BadZipFile as exc:
        raise IngestError(
            "This Excel file could not be read. It may be damaged or password-protected."
        ) from exc
    if size > MAX_SHEET_XML:
        raise IngestError(TOO_BIG)


def load_workbook(path: Path) -> Any:
    _check_size(path)
    try:
        return openpyxl.load_workbook(path, data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, OSError, ValueError) as exc:
        raise IngestError(
            "This Excel file could not be read. It may be damaged or password-protected."
        ) from exc


def sheet_grid(ws: Any) -> Grid:
    """Sparse grid of non-empty cells, with merged ranges filled from their top-left."""
    grid: Grid = {}
    for (r, c), cell in ws._cells.items():  # existing cells only; never the full dimension
        text = cell_text(cell.value)
        if text is not None:
            grid.setdefault(r - 1, {})[c - 1] = text
    for merged in ws.merged_cells.ranges:
        top = grid.get(merged.min_row - 1, {}).get(merged.min_col - 1)
        area = (merged.max_row - merged.min_row + 1) * (merged.max_col - merged.min_col + 1)
        if top is None or area > MAX_MERGE_FILL:
            continue
        for r in range(merged.min_row - 1, merged.max_row):
            row = grid.setdefault(r, {})
            for c in range(merged.min_col - 1, merged.max_col):
                row[c] = top
    return grid


def _horizontal_merge_rows(ws: Any) -> set[int]:
    return {m.min_row - 1 for m in ws.merged_cells.ranges if m.max_col > m.min_col}


def _blocks(grid: Grid) -> list[list[int]]:
    blocks: list[list[int]] = []
    current: list[int] = []
    for r in sorted(grid):
        if current and r != current[-1] + 1:
            blocks.append(current)
            current = []
        current.append(r)
    if current:
        blocks.append(current)
    return blocks


def _span(grid: Grid, rows: list[int]) -> list[int]:
    return sorted({c for r in rows for c in grid[r]})


def _tables_in_sheet(ws: Any, grid: Grid) -> list[_Table]:
    band_rows = _horizontal_merge_rows(ws)
    tables: list[_Table] = []
    for block in _blocks(grid):
        if all(len(grid[r]) <= 1 for r in block):
            continue  # titles and notes
        while len(grid[block[0]]) <= 1:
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
        header: list[str | None] = [first.get(c) for c in span]
        if block[0] in band_rows and len(block) > 1 and _string_share(grid[block[1]]) >= 0.99:
            second = grid[block[1]]
            header_rows.append(block[1])
            combined: list[str | None] = []
            for i, c in enumerate(span):
                top, bottom = header[i], second.get(c)
                if top and bottom and top != bottom:
                    combined.append(f"{top} / {bottom}")
                else:
                    combined.append(bottom or top)
            header = combined
        data = [r for r in block if r not in header_rows]
        table = _Table(header, header_rows, span, data)
        table.data_string_share = sum(_string_share(grid[r]) for r in data[:50]) / max(
            1, len(data[:50])
        )
        tables.append(table)
    return tables


def _serial_dates(values: list[str | None], header: str, type_: str) -> bool:
    if type_ not in ("integer", "decimal"):
        return False
    present = [float(v) for v in values if v is not None]
    return (
        bool(present)
        and bool(_DATE_HEADER.search(header))
        and min(present) >= SERIAL_MIN
        and max(present) <= SERIAL_MAX
    )


def _proposal(
    ws_title: str, grid: Grid, table: _Table, key: str, label: str
) -> TableProposal | None:
    rows = list(table.rows)
    excluded: list[int] = []
    while rows:
        last = grid[rows[-1]]
        first_value = last[min(last)] if last else ""
        if _TOTAL.match(first_value):
            excluded.append(rows.pop())
        else:
            break
    columns = [
        c for i, c in enumerate(table.columns) if table.header[i] or any(c in grid[r] for r in rows)
    ]
    if not rows or not columns:
        return None
    header = [table.header[table.columns.index(c)] for c in columns]
    names = safe_column_names(header)
    sample_rows = rows[:SAMPLE_ROWS]
    proposals: list[ColumnProposal] = []
    for name, original, c in zip(names, header, columns, strict=True):
        values = [grid[r].get(c) for r in sample_rows]
        result = infer_type(values)
        fmt, warnings, sample = result.format, list(result.warnings), values[:SHOWN_SAMPLES]
        if _serial_dates(values, original or name, result.type):
            result.type, fmt = "date", EXCEL_SERIAL
            warnings.append("Looks like Excel serial dates: converted to dates")
            sample = [serial_to_iso(v) for v in sample]
        detection = detect_column(original or name, values)
        proposals.append(
            ColumnProposal(
                name=name,
                original_name=(original or "")[:MAX_NAME],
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
    first_row, last_row = rows[0], rows[-1]
    kept = set(rows)
    skipped = [r + 1 for r in range(first_row, last_row + 1) if r not in kept]
    return TableProposal(
        key=key,
        label=label,
        sheet=ws_title,
        columns=proposals,
        row_count=len(rows),
        header_rows=[r + 1 for r in table.header_rows],
        first_data_row=first_row + 1,
        last_data_row=last_row + 1,
        column_indexes=[c + 1 for c in columns],
        excluded_rows=sorted(r + 1 for r in excluded),
        skipped_rows=skipped,
    )


def _grids(wb: Any) -> list[tuple[Any, Grid]]:
    grids = []
    total = 0
    for ws in wb.worksheets:
        grid = sheet_grid(ws)
        total += sum(len(row) for row in grid.values())
        if total > MAX_CELLS:
            raise IngestError(TOO_BIG)
        grids.append((ws, grid))
    return grids


def propose_excel(path: Path) -> list[TableProposal]:
    wb = load_workbook(path)
    proposals: list[TableProposal] = []
    for si, (ws, grid) in enumerate(_grids(wb), start=1):
        tables = _tables_in_sheet(ws, grid)
        for ti, table in enumerate(tables, start=1):
            label = ws.title if len(tables) == 1 else f"{ws.title} (table {ti})"
            proposal = _proposal(ws.title, grid, table, f"sheet{si}-table{ti}", label)
            if proposal is not None:
                proposals.append(proposal)
    if not proposals:
        raise IngestError("No tables were found in this workbook.")
    return proposals


def table_rows(path: Path, table: TableProposal) -> list[list[str | None]]:
    """The exact data rows the proposal described, read the same way (ING-4)."""
    wb = load_workbook(path)
    try:
        ws = wb[table.sheet or ""]
    except KeyError as exc:
        raise IngestError("The sheet in this workbook has changed. Upload it again.") from exc
    grid = sheet_grid(ws)
    skip = set(table.excluded_rows) | set(table.skipped_rows)
    columns = [c - 1 for c in table.column_indexes]
    return [
        [grid.get(r - 1, {}).get(c) for c in columns]
        for r in range(table.first_data_row, table.last_data_row + 1)
        if r not in skip
    ]
