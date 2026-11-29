from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ColumnType = Literal["string", "integer", "decimal", "boolean", "date", "datetime"]
COLUMN_TYPES: tuple[ColumnType, ...] = (
    "string",
    "integer",
    "decimal",
    "boolean",
    "date",
    "datetime",
)
FileFormat = Literal["csv", "tsv", "xlsx", "parquet"]


class IngestError(Exception):
    """A problem with the user's file. The message is shown to the user as-is."""


@dataclass
class ColumnProposal:
    name: str
    original_name: str
    type: ColumnType
    nullable: bool
    sample: list[str | None]
    warnings: list[str] = field(default_factory=list)
    format: str | None = None  # strptime format for date/datetime parsed from text
    classification: str = "internal"  # ING-5, from storey_privacy.detect_column
    pii_type: str | None = None
    quasi_identifier: bool = False


@dataclass
class TableProposal:
    key: str
    label: str
    sheet: str | None
    columns: list[ColumnProposal]
    row_count: int
    header_rows: list[int] = field(default_factory=list)
    first_data_row: int = 0
    last_data_row: int = 0
    first_column: int = 0
    column_indexes: list[int] = field(default_factory=list)
    excluded_rows: list[int] = field(default_factory=list)
    skipped_rows: list[int] = field(default_factory=list)  # blank/note rows in range
    warnings: list[str] = field(default_factory=list)


def table_to_dict(table: TableProposal) -> dict[str, Any]:
    return asdict(table)


def table_from_dict(data: dict[str, Any]) -> TableProposal:
    columns = [ColumnProposal(**c) for c in data["columns"]]
    return TableProposal(**{**data, "columns": columns})
