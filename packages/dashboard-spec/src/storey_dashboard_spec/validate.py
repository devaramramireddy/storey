"""Validate a Dashboard Spec against the schema plus cross-references (DSH-1)."""

import json
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, relevance

MAX_BYTES = 1_000_000
MAX_ERRORS = 10


@cache
def schema() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        files("storey_dashboard_spec").joinpath("dashboard.schema.json").read_text()
    )
    return data


@cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(schema())


WIDGET_KINDS = ["kpi", "bar", "line", "table", "text", "filter"]


def _path(error: ValidationError, extra: tuple[Any, ...] = ()) -> str:
    out = ""
    for part in (*error.absolute_path, *extra):
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "dashboard"


def _short(error: ValidationError) -> str:
    """jsonschema messages echo the value; keep them short for long or hostile input."""
    limits = {
        "maxLength": "is longer than {} characters",
        "minLength": "is shorter than {} characters",
        "maxItems": "has more than {} items",
        "minItems": "needs at least {} item(s)",
        "maximum": "must be at most {}",
        "minimum": "must be at least {}",
    }
    if error.validator in limits:
        return limits[str(error.validator)].format(error.validator_value)
    if error.validator == "pattern":
        return "has characters that aren't allowed (use letters, numbers, - and _)"
    if error.validator == "enum" and isinstance(error.validator_value, list):
        return f"must be one of {', '.join(map(str, error.validator_value))}"
    if error.validator == "const":
        return f"must be {error.validator_value!r}"
    return error.message if len(error.message) <= 200 else f"is not valid ({error.validator})"


def _messages(error: ValidationError) -> list[str]:
    if error.validator == "oneOf" and error.context and isinstance(error.instance, dict):
        kind = error.instance.get("type")
        if kind in WIDGET_KINDS:
            branch = WIDGET_KINDS.index(kind)
            mine = [e for e in error.context if e.relative_schema_path[0] == branch]
            return [f"{_path(error, tuple(e.relative_path))}: {_short(e)}" for e in mine] or [
                f"{_path(error)}: is not a valid {kind} widget"
            ]
        if "type" in error.instance:
            return [f"{_path(error)}: unknown widget type {str(kind)[:40]!r}"]
    return [f"{_path(error)}: {_short(error)}"]


def validate(spec: Any) -> list[str]:
    errors = [
        m for e in sorted(_validator().iter_errors(spec), key=relevance) for m in _messages(e)
    ]
    if errors:
        return errors[:MAX_ERRORS]
    if len(json.dumps(spec)) > MAX_BYTES:
        return ["This dashboard is too large (more than 1 MB). Split it into fewer pages."]
    problems: list[str] = []
    widget_ids: set[str] = set()
    page_ids: set[str] = set()
    for p, page in enumerate(spec["pages"]):
        if page["id"] in page_ids:
            problems.append(f"pages[{p}]: page id {page['id']!r} is used twice")
        page_ids.add(page["id"])
        on_page = set()
        for w in page["widgets"]:
            if w["id"] in widget_ids:
                problems.append(f"pages[{p}]: widget id {w['id']!r} is used twice")
            widget_ids.add(w["id"])
            on_page.add(w["id"])
        for breakpoint, items in page["layout"].items():
            for item in items:
                if item["i"] not in on_page:
                    problems.append(
                        f"pages[{p}].layout.{breakpoint}: {item['i']!r} "
                        "is not a widget on this page"
                    )
    return problems[:MAX_ERRORS]


def empty_dashboard(title: str) -> dict[str, Any]:
    """Same shape as the TypeScript emptyDashboard()."""
    import uuid

    return {
        "version": 1,
        "title": title[:120] or "Untitled",
        "theme": {"palette": "storey", "mode": "light", "font": "inter"},
        "pages": [
            {
                "id": f"p{uuid.uuid4().hex[:12]}",
                "title": "Page 1",
                "widgets": [],
                "layout": {"desktop": []},
            }
        ],
    }
