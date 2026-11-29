"""Build a published extract: every widget's result for every published filter
choice, with small groups removed (PUB-1, PUB-3, ADR 0016). Synchronous; the worker
runs it in a thread."""

import itertools
import json
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from storey_api.widgets import FilterValue, WidgetIncomplete, plan_widget, postprocess
from storey_formula.errors import FormulaError
from storey_semantic import model as sm
from storey_semantic.compiler import (
    ROW_COUNT,
    QueryError,
    compile_query,
    field_range_query,
)
from storey_semantic.executor import Executor, executor_for
from storey_semantic.query import DimensionRef, SemanticQuery

MAX_COMBINATIONS = 2000
MAX_BYTES = 20 * 1024 * 1024
MAX_DROPDOWN_VALUES = 500


class PublishError(Exception):
    """The dashboard can't be published as is; the message says why."""


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    value: FilterValue | None


def combination_key(choices: dict[str, str]) -> str:
    """Stable key for a set of filter choices; "All" choices are omitted."""
    parts = [f"{fid}={key}" for fid, key in sorted(choices.items()) if key != "all"]
    return "|".join(parts) or "all"


def _date_presets(widget: dict[str, Any], latest: date) -> list[Choice]:
    ds, field = widget["dataset_id"], widget["field"]

    def between(start: date, end: date) -> FilterValue:
        return FilterValue(ds, field, start=start.isoformat(), end=end.isoformat())

    year_ago = (
        latest.replace(year=latest.year - 1) + timedelta(days=1)
        if not (latest.month == 2 and latest.day == 29)
        else latest - timedelta(days=364)
    )
    return [
        Choice("all", "All time", None),
        Choice("this_year", "This year", between(date(latest.year, 1, 1), latest)),
        Choice(
            "last_year",
            "Last year",
            between(date(latest.year - 1, 1, 1), date(latest.year - 1, 12, 31)),
        ),
        Choice("last_12m", "Last 12 months", between(year_ago, latest)),
        Choice("last_3m", "Last 3 months", between(latest - timedelta(days=91), latest)),
    ]


def suppress(counts: list[int], k: int) -> list[bool]:
    """Which groups may be shown (ADR 0016, review I1).

    Groups under k rows are hidden (primary). If the hidden rows together are
    still fewer than k, the smallest shown groups are hidden as well
    (secondary), so "total minus what is shown" never reveals a small group.
    """
    keep = [c >= k for c in counts]
    hidden = sum(c for c, kept in zip(counts, keep, strict=True) if not kept)
    if 0 < hidden < k:
        for i in sorted((i for i, kept in enumerate(keep) if kept), key=lambda i: counts[i]):
            keep[i] = False
            hidden += counts[i]
            if hidden >= k:
                break
    return keep


def filter_choices(
    widget: dict[str, Any], model: sm.SemanticModel, executor: Executor, k: int = 5
) -> list[Choice]:
    ds, field = widget["dataset_id"], widget["field"]
    if widget["control"] == "date_range":
        result = executor.run(field_range_query(model, ds, field).sql)
        latest = result.rows[0][1] if result.rows else None
        if not latest:
            return [Choice("all", "All time", None)]
        return _date_presets(widget, date.fromisoformat(str(latest)[:10]))
    query = SemanticQuery(
        dataset=ds,
        dimensions=[DimensionRef(field)],
        sort=[(field, "asc")],
        limit=MAX_DROPDOWN_VALUES,
    )
    rows = executor.run(compile_query(model, query, include_row_count=True).sql).rows
    shown = suppress([int(r[-1] or 0) for r in rows], k)
    values = [r[0] for r, ok in zip(rows, shown, strict=True) if ok and r[0] is not None]
    return [Choice("all", "All", None)] + [
        Choice(f"v{i}", str(v), FilterValue(ds, field, values=[v])) for i, v in enumerate(values)
    ]


def _widget_result(
    widget: dict[str, Any],
    filters: list[FilterValue],
    model: sm.SemanticModel,
    executor: Executor,
    k: int,
) -> tuple[dict[str, Any], int]:
    try:
        query = plan_widget(widget, filters)
        if query is None:
            return {}, 0
        result = executor.run(compile_query(model, query, include_row_count=True).sql)
    except (WidgetIncomplete, QueryError, FormulaError, ValueError) as err:
        return {"error": getattr(err, "message", None) or str(err)}, 0
    columns = [c for c in result.columns if c != ROW_COUNT]
    shown = suppress([int(r[-1] or 0) for r in result.rows], k)
    kept = [list(r[:-1]) for r, ok in zip(result.rows, shown, strict=True) if ok]
    removed = len(result.rows) - len(kept)
    single_value = widget["type"] == "kpi" and not (
        widget.get("time_field") and widget.get("grain")
    )
    if single_value and not kept:
        return {"hidden": True}, removed
    return {"columns": columns, "rows": postprocess(widget, kept)}, removed


def _formats(widgets: list[dict[str, Any]], model: sm.SemanticModel) -> dict[str, Any]:
    """How each widget's measures are displayed (viewers have no model)."""
    out: dict[str, Any] = {}
    for w in widgets:
        ds = next((d for d in model.datasets if d.id == w.get("dataset_id")), None)
        names = [w["measure"]] if w.get("measure") else list(w.get("measures") or [])
        found = {
            m.name: {"format": m.format, "decimals": m.decimals, "currency": m.currency}
            for name in names
            for m in (ds.measures if ds else [])
            if m.name.lower() == name.lower()
        }
        if found:
            out[w["id"]] = found
    return out


def _chat_source(
    page: dict[str, Any], widget: dict[str, Any], choices: dict[str, list[Choice]]
) -> dict[str, Any]:
    kind = widget["type"]
    measures = [widget["measure"]] if kind == "kpi" else list(widget.get("measures", []))
    dimensions = {
        "kpi": [widget.get("time_field")],
        "bar": [widget.get("dimension")],
        "line": [widget.get("time_field")],
        "table": list(widget.get("dimensions", [])),
    }.get(kind, [])
    filter_labels: dict[str, str] = {"all": "All"}
    options = [[(fid, choice) for choice in values] for fid, values in choices.items()]
    filter_keys: list[str] = []
    for combo in itertools.product(*options) if options else [()]:
        key = combination_key({fid: choice.key for fid, choice in combo})
        filter_keys.append(key)
        if combo:
            filter_labels[key] = ", ".join(choice.label for _, choice in combo)
    return {
        "id": widget["id"],
        "page_id": page["id"],
        "label": widget.get("title") or kind.title(),
        "measures": [name for name in measures if name],
        "dimensions": [name for name in dimensions if name],
        "filter_keys": filter_keys,
        "filter_labels": filter_labels,
    }


def build_extract(spec: dict[str, Any], model: sm.SemanticModel, k: int) -> dict[str, Any]:
    if k < 5:
        raise PublishError("k must be at least 5")
    executor = executor_for(model)
    pages: dict[str, Any] = {}
    suppressed = 0
    chat_sources: list[dict[str, Any]] = []
    total = 0
    plans: list[tuple[dict[str, Any], dict[str, list[Choice]]]] = []
    for page in spec["pages"]:
        filters = [
            w
            for w in page["widgets"]
            if w["type"] == "filter" and w.get("field") and w.get("dataset_id")
        ]
        choices: dict[str, list[Choice]] = {}
        for w in filters:
            try:
                choices[w["id"]] = filter_choices(w, model, executor, k)
            except (QueryError, FormulaError) as err:
                raise PublishError(
                    f"The filter '{w.get('title') or w['field']}' can't be published: "
                    f"{getattr(err, 'message', err)}"
                ) from None
        count = 1
        for cs in choices.values():
            count *= len(cs)
        total += count
        if total > MAX_COMBINATIONS:
            raise PublishError(
                f"This dashboard has too many filter combinations to publish (more than "
                f"{MAX_COMBINATIONS}). Use fewer filters or filters with fewer values."
            )
        plans.append((page, choices))
    for page, choices in plans:
        widgets = [w for w in page["widgets"] if w["type"] not in ("text", "filter")]
        chat_sources.extend(_chat_source(page, widget, choices) for widget in widgets)
        results: dict[str, Any] = {}
        options = [[(fid, c) for c in cs] for fid, cs in choices.items()]
        for combo in itertools.product(*options) if options else [()]:
            values = [c.value for _, c in combo if c.value is not None]
            key = combination_key({fid: c.key for fid, c in combo})
            out: dict[str, Any] = {}
            for w in widgets:
                out[w["id"]], removed = _widget_result(w, values, model, executor, k)
                suppressed += removed
            results[key] = out
        pages[page["id"]] = {
            "formats": _formats(widgets, model),
            "filters": {
                fid: [{"key": c.key, "label": c.label} for c in cs] for fid, cs in choices.items()
            },
            "results": results,
        }
    extract = {
        "version": 1,
        "k": k,
        "pages": pages,
        "chat": {"sources": chat_sources},
        "suppressed": suppressed,
    }
    if len(json.dumps(extract)) > MAX_BYTES:
        raise PublishError(
            "This dashboard's published data would be too large. Show fewer rows or filters."
        )
    return extract


def count_combinations(spec: dict[str, Any], model: sm.SemanticModel, k: int = 5) -> int:
    executor = executor_for(model)
    total = 0
    for page in spec["pages"]:
        count = 1
        for w in page["widgets"]:
            if w["type"] == "filter" and w.get("field") and w.get("dataset_id"):
                try:
                    count *= len(filter_choices(w, model, executor, k))
                except (QueryError, FormulaError):
                    continue
        total += count
    return total
