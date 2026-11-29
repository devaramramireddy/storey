import copy
from typing import Any

import pytest

from storey_dashboard_spec.validate import validate

DS = "0190a000-0000-7000-8000-0000000000d1"


def spec() -> dict[str, Any]:
    return {
        "version": 1,
        "title": "Sales overview",
        "theme": {"palette": "storey", "mode": "light", "font": "inter"},
        "pages": [
            {
                "id": "p1",
                "title": "Overview",
                "widgets": [
                    {
                        "id": "k1",
                        "type": "kpi",
                        "title": "Sales",
                        "dataset_id": DS,
                        "measure": "Total Sales",
                        "time_field": "txn_date",
                        "grain": "month",
                        "comparison": {"kind": "previous_period"},
                        "sparkline": True,
                        "rules": [{"op": "gt", "value": 0, "tone": "good"}],
                        "style": {"icon": "money", "align": "left", "emphasis": "large"},
                    },
                    {
                        "id": "b1",
                        "type": "bar",
                        "dataset_id": DS,
                        "measures": ["Deals"],
                        "dimension": "unit_type",
                        "stacked": False,
                        "orientation": "vertical",
                        "sort": {"by": "Deals", "direction": "desc"},
                        "limit": 10,
                    },
                    {
                        "id": "l1",
                        "type": "line",
                        "dataset_id": DS,
                        "measures": ["Total Sales"],
                        "time_field": "txn_date",
                        "grain": "month",
                    },
                    {
                        "id": "f1",
                        "type": "filter",
                        "dataset_id": DS,
                        "field": "unit_type",
                        "control": "dropdown",
                        "multiple": True,
                    },
                ],
                "layout": {
                    "desktop": [
                        {"i": "k1", "x": 0, "y": 0, "w": 3, "h": 2},
                        {"i": "b1", "x": 3, "y": 0, "w": 9, "h": 4},
                        {"i": "l1", "x": 0, "y": 4, "w": 12, "h": 4},
                        {"i": "f1", "x": 0, "y": 2, "w": 3, "h": 1},
                    ]
                },
            },
            {
                "id": "p2",
                "title": "Detail",
                "widgets": [
                    {
                        "id": "t1",
                        "type": "table",
                        "dataset_id": DS,
                        "measures": ["Deals"],
                        "dimensions": ["Projects.community"],
                        "limit": 20,
                    },
                    {"id": "x1", "type": "text", "markdown": "# Notes\n\nAll figures in **AED**."},
                ],
                "layout": {
                    "desktop": [
                        {"i": "t1", "x": 0, "y": 0, "w": 8, "h": 6},
                        {"i": "x1", "x": 8, "y": 0, "w": 4, "h": 3},
                    ]
                },
            },
        ],
    }


def test_valid_spec_passes() -> None:
    assert validate(spec()) == []


def mutate(change: Any) -> list[str]:
    s = copy.deepcopy(spec())
    change(s)
    return validate(s)


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda s: s["pages"][0]["widgets"][0].update(colour="red"), "colour"),
        (
            lambda s: s["pages"][1]["widgets"].append(dict(s["pages"][0]["widgets"][0])),
            "used twice",
        ),
        (
            lambda s: s["pages"][0]["layout"]["desktop"].append(
                {"i": "zz", "x": 0, "y": 0, "w": 1, "h": 1}
            ),
            "zz",
        ),
        (lambda s: s.update(pages=[dict(s["pages"][0], id=f"p{i}") for i in range(21)]), "pages"),
        (lambda s: s["pages"][1]["widgets"][1].update(markdown="x" * 10_001), "markdown"),
        (lambda s: s["theme"].update(mode="neon"), "mode"),
        (lambda s: s["pages"][0]["widgets"][1].update(limit=51), "limit"),
        (lambda s: s["pages"][0]["widgets"][1].update(type="pie"), "widgets[1]"),
        (lambda s: s.update(pages=[]), "pages"),
        (lambda s: s["pages"][0].update(id="bad id!"), "id"),
        (lambda s: s.update(version=2), "version"),
        (lambda s: s["pages"][1].update(id="p1"), "page id"),
    ],
)
def test_invalid_specs_have_readable_errors(change: Any, fragment: str) -> None:
    errors = mutate(change)
    assert errors, "expected an error"
    assert any(fragment in e for e in errors), errors


def test_oversized_spec_rejected() -> None:
    s = spec()
    s["pages"][1]["widgets"] = [
        {"id": f"x{i}", "type": "text", "markdown": "y" * 9_999} for i in range(50)
    ]
    s["pages"] += [dict(s["pages"][1], id=f"q{i}") for i in range(3)]
    assert any("too large" in e for e in validate(s))


def test_non_object_is_rejected() -> None:
    assert validate([]) != []


def test_empty_dashboard_is_valid() -> None:
    from storey_dashboard_spec.validate import empty_dashboard

    assert validate(empty_dashboard("Sales")) == []


def test_half_configured_widgets_are_valid() -> None:
    """M1.4 review C2: new widgets must save before every field is chosen."""
    s = spec()
    s["pages"][0]["widgets"] = [
        {"id": "k", "type": "kpi", "dataset_id": "", "measure": ""},
        {"id": "b", "type": "bar", "dataset_id": DS, "measures": [""], "dimension": ""},
        {
            "id": "l",
            "type": "line",
            "dataset_id": DS,
            "measures": [""],
            "time_field": "",
            "grain": "month",
        },
        {"id": "f", "type": "filter", "dataset_id": DS, "field": "", "control": "dropdown"},
    ]
    s["pages"][0]["layout"]["desktop"] = []
    assert validate(s) == []
