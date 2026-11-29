"""Structured semantic queries: the only way widgets and chat ask for data."""

from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Literal

TimeGrain = Literal["day", "week", "month", "quarter", "year"]
FilterOp = Literal[
    "eq",
    "neq",
    "in",
    "not_in",
    "gt",
    "gte",
    "lt",
    "lte",
    "between",
    "is_null",
    "not_null",
    "contains",
]
MAX_LIMIT = 10_000
Value = str | int | float | bool


@dataclass(frozen=True)
class DimensionRef:
    field: str  # "column", "calculated column" or "Dataset.column"
    grain: TimeGrain | None = None


@dataclass(frozen=True)
class Filter:
    field: str
    op: FilterOp
    values: list[Value] = dc_field(default_factory=list)


@dataclass
class SemanticQuery:
    dataset: str
    measures: list[str] = dc_field(default_factory=list)
    dimensions: list[DimensionRef] = dc_field(default_factory=list)
    filters: list[Filter] = dc_field(default_factory=list)
    sort: list[tuple[str, Literal["asc", "desc"]]] = dc_field(default_factory=list)
    limit: int = 1000

    def __post_init__(self) -> None:
        if not 1 <= self.limit <= MAX_LIMIT:
            raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
