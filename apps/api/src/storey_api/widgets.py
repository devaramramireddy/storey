"""Turn dashboard widgets into semantic queries (DSH-8).

The web app never builds queries; it sends filter values and gets widget data.
M1.5 reuses this planner to decide exactly what a published extract must contain.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from storey_semantic.query import DimensionRef, Filter, SemanticQuery

KPI_PERIODS = 12
LINE_LIMIT = 1000


class WidgetIncomplete(Exception):
    """The widget isn't fully configured yet; the message says what to choose."""


@dataclass(frozen=True)
class FilterValue:
    dataset_id: str
    field: str
    values: list[str | int | float | bool] | None = None
    start: str | None = None
    end: str | None = None


@dataclass
class _Builder:
    widget: dict[str, Any]
    filters: list[Filter] = field(default_factory=list)

    def need(self, key: str, label: str) -> Any:
        value = self.widget.get(key)
        if value in (None, "", []) or (isinstance(value, list) and "" in value):
            raise WidgetIncomplete(f"Choose a {label} for this widget")
        return value


def _filters(dataset_id: str, values: list[FilterValue]) -> list[Filter]:
    out: list[Filter] = []
    for f in values:
        if f.dataset_id != dataset_id:
            continue  # M1: filters apply to widgets on the same dataset only
        if f.values:
            out.append(Filter(f.field, "in", list(f.values)))
        elif f.start and f.end:
            out.append(Filter(f.field, "between", [f.start, f.end]))
        elif f.start:
            out.append(Filter(f.field, "gte", [f.start]))
        elif f.end:
            out.append(Filter(f.field, "lte", [f.end]))
    return out


def _label(field_name: str, grain: str | None) -> str:
    return f"{field_name} ({grain})" if grain else field_name


def plan_widget(widget: dict[str, Any], filters: list[FilterValue]) -> SemanticQuery | None:
    kind = widget["type"]
    if kind in ("text", "filter"):
        return None
    b = _Builder(widget)
    dataset = b.need("dataset_id", "dataset")
    where = _filters(dataset, filters)
    if kind == "kpi":
        measure = b.need("measure", "measure")
        time_field, grain = widget.get("time_field"), widget.get("grain")
        if time_field and grain:
            return SemanticQuery(
                dataset=dataset,
                measures=[measure],
                dimensions=[DimensionRef(time_field, grain)],
                filters=where,
                sort=[(_label(time_field, grain), "desc")],
                limit=KPI_PERIODS,
            )
        return SemanticQuery(dataset=dataset, measures=[measure], filters=where)
    if kind == "bar":
        measures = b.need("measures", "measure")
        dimension = b.need("dimension", "category")
        grain = widget.get("grain")
        sort = widget.get("sort")
        order: list[tuple[str, Literal["asc", "desc"]]] = [(measures[0], "desc")]  # deterministic
        if sort:
            by = _label(dimension, grain) if sort["by"] == dimension else sort["by"]
            order = [(by, sort["direction"])]
        return SemanticQuery(
            dataset=dataset,
            measures=list(measures),
            dimensions=[DimensionRef(dimension, grain)],
            filters=where,
            sort=order,
            limit=int(widget.get("limit", 10)),
        )
    if kind == "line":
        measures = b.need("measures", "measure")
        time_field = b.need("time_field", "date column")
        grain = widget.get("grain", "month")
        return SemanticQuery(
            dataset=dataset,
            measures=list(measures),
            dimensions=[DimensionRef(time_field, grain)],
            filters=where,
            sort=[(_label(time_field, grain), "desc")],  # latest periods; postprocess re-orders
            limit=LINE_LIMIT,
        )
    if kind == "table":
        measures = list(widget.get("measures", []))
        dimensions = list(widget.get("dimensions", []))
        if not measures and not dimensions:
            raise WidgetIncomplete("Choose at least one column or measure for this table")
        sort = widget.get("sort")
        default: tuple[str, Literal["asc", "desc"]] = (
            (measures[0], "desc") if measures else (dimensions[0], "asc")
        )
        return SemanticQuery(
            dataset=dataset,
            measures=measures,
            dimensions=[DimensionRef(d) for d in dimensions],
            filters=where,
            sort=[(sort["by"], sort["direction"])] if sort else [default],
            limit=int(widget.get("limit", 100)),
        )
    raise WidgetIncomplete(f"Unknown widget type {kind}")


def postprocess(widget: dict[str, Any], rows: list[list[Any]]) -> list[list[Any]]:
    """Line charts query the latest periods first; show them oldest to newest."""
    return list(reversed(rows)) if widget.get("type") == "line" else rows
