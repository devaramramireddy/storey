from pathlib import Path
from typing import Any

import polars as pl
import pytest

from storey_api.extract import MAX_COMBINATIONS, PublishError, build_extract, combination_key
from storey_semantic import model as sm

DS = "ds1"


@pytest.fixture
def model(tmp_path: Path) -> sm.SemanticModel:
    rows = (
        [("Villa", "2025-01-10", 100.0)] * 6
        + [("Apartment", "2025-02-10", 10.0)] * 3
        + [("Townhouse", "2024-06-01", 50.0)] * 7
    )
    df = pl.DataFrame(rows, schema=["unit_type", "d", "price"], orient="row").with_columns(
        pl.col("d").str.to_date()
    )
    path = tmp_path / "s.parquet"
    df.write_parquet(path)
    ds = sm.Dataset(
        DS,
        "Sales",
        str(path),
        [sm.Column("unit_type", "string"), sm.Column("d", "date"), sm.Column("price", "number")],
        measures=[sm.Measure("Total", "SUM([price])"), sm.Measure("Deals", "COUNT([price])")],
    )
    return sm.SemanticModel([ds], [])


def spec(widgets: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": 1,
        "title": "S",
        "theme": {"palette": "storey", "mode": "light", "font": "inter"},
        "pages": [{"id": "p1", "title": "P", "widgets": widgets, "layout": {"desktop": []}}],
    }


BAR = {
    "id": "b1",
    "type": "bar",
    "dataset_id": DS,
    "measures": ["Deals"],
    "dimension": "unit_type",
    "sort": {"by": "unit_type", "direction": "asc"},
}
KPI = {"id": "k1", "type": "kpi", "dataset_id": DS, "measure": "Total"}
DROPDOWN = {
    "id": "f1",
    "type": "filter",
    "dataset_id": DS,
    "field": "unit_type",
    "control": "dropdown",
    "multiple": True,
}
DATES = {"id": "f2", "type": "filter", "dataset_id": DS, "field": "d", "control": "date_range"}


def test_small_groups_are_removed_and_counted(model: sm.SemanticModel) -> None:
    extract = build_extract(spec([BAR]), model, k=5)
    results = extract["pages"]["p1"]["results"][combination_key({})]
    # Apartment (3) is under k; Villa (6) is hidden too, or All - Villa - Townhouse
    # would reveal Apartment exactly (secondary suppression, review I1).
    assert results["b1"] == {"columns": ["unit_type", "Deals"], "rows": [["Townhouse", 7]]}
    assert extract["suppressed"] == 2
    assert extract["k"] == 5


def test_hidden_rows_always_add_up_to_at_least_k() -> None:
    from storey_api.extract import suppress

    counts = [7, 6, 3]
    kept = suppress(counts, k=5)
    assert kept == [True, False, False]
    assert suppress([7, 6, 5], k=5) == [True, True, True]  # nothing hidden: fine
    assert suppress([9, 8, 1, 2], k=5) == [True, False, False, False]  # 1+2 < 5, add 8
    assert suppress([2], k=5) == [False]


def test_dropdown_lists_only_values_with_at_least_k_rows(model: sm.SemanticModel) -> None:
    extract = build_extract(spec([BAR, KPI, DROPDOWN]), model, k=5)
    page = extract["pages"]["p1"]
    # Apartment (3 rows) is never listed; Villa is held back with it so the
    # "All" KPI minus the listed choices can't reveal Apartment's total.
    assert [c["label"] for c in page["filters"]["f1"]] == ["All", "Townhouse"]
    townhouse = page["filters"]["f1"][1]["key"]
    assert page["results"][combination_key({"f1": townhouse})]["k1"]["rows"] == [[350.0]]
    assert len(page["results"]) == 2


def test_date_presets_relative_to_latest_date(model: sm.SemanticModel) -> None:
    extract = build_extract(spec([KPI, DATES]), model, k=5)
    page = extract["pages"]["p1"]
    labels = [c["label"] for c in page["filters"]["f2"]]
    assert labels == ["All time", "This year", "Last year", "Last 12 months", "Last 3 months"]
    this_year = next(c for c in page["filters"]["f2"] if c["label"] == "This year")["key"]
    # 2025 rows: 6 villas (600) + 3 apartments (30) = 9 rows >= k
    assert page["results"][combination_key({"f2": this_year})]["k1"]["rows"] == [[630.0]]


def test_widget_errors_are_kept_per_widget(model: sm.SemanticModel) -> None:
    broken = {"id": "k9", "type": "kpi", "dataset_id": DS, "measure": "Gone"}
    results = build_extract(spec([KPI, broken]), model, k=5)["pages"]["p1"]["results"][
        combination_key({})
    ]
    assert "error" in results["k9"]
    assert results["k1"] == {"columns": ["Total"], "rows": [[980.0]]}


def test_row_count_column_never_leaks(model: sm.SemanticModel) -> None:
    extract = build_extract(spec([BAR, KPI]), model, k=5)
    assert "__rows" not in str(extract)


def test_chat_catalogue_references_only_frozen_widget_series(model: sm.SemanticModel) -> None:
    extract = build_extract(spec([BAR, KPI, DROPDOWN]), model, k=5)
    sources = {source["id"]: source for source in extract["chat"]["sources"]}
    assert sources["b1"]["label"] == "Bar"
    assert sources["b1"]["measures"] == ["Deals"]
    assert sources["b1"]["dimensions"] == ["unit_type"]
    assert sources["b1"]["filter_keys"] == ["all", "f1=v0"]
    assert sources["b1"]["filter_labels"] == {"all": "All", "f1=v0": "Townhouse"}
    assert sources["k1"]["measures"] == ["Total"]
    text = str(extract["chat"])
    assert DS not in text
    assert "SUM(" not in text and "COUNT(" not in text


def test_too_many_combinations_fail_clearly(
    model: sm.SemanticModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    import storey_api.extract as module

    monkeypatch.setattr(module, "MAX_COMBINATIONS", 1)  # All + Townhouse = 2
    with pytest.raises(PublishError, match="too many filter combinations"):
        build_extract(spec([KPI, DROPDOWN]), model, k=5)
    assert MAX_COMBINATIONS == 2000


def test_combination_keys_are_order_independent() -> None:
    assert combination_key({"b": "x", "a": "y"}) == combination_key({"a": "y", "b": "x"})
    assert combination_key({}) == "all"


def test_measure_formats_travel_with_the_extract(tmp_path: Path, model: sm.SemanticModel) -> None:
    ds = model.datasets[0]
    priced = sm.SemanticModel(
        [
            sm.Dataset(
                ds.id,
                ds.name,
                ds.parquet_path,
                ds.columns,
                measures=[
                    sm.Measure(
                        "Total", "SUM([price])", format="currency", decimals=0, currency="AED"
                    )
                ],
            )
        ],
        [],
    )
    extract = build_extract(spec([KPI]), priced, k=5)
    assert extract["pages"]["p1"]["formats"] == {
        "k1": {"Total": {"format": "currency", "decimals": 0, "currency": "AED"}}
    }
