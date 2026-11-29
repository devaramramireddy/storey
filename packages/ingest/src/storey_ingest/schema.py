from dataclasses import dataclass, field
from typing import Literal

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
    warnings: list[str] = field(default_factory=list)
