import pytest

from storey_ingest.infer import infer_type, safe_column_names


def test_safe_column_names() -> None:
    assert safe_column_names(["Price", "price", " ", None, "Area (sqft)"]) == [
        "Price",
        "price_2",
        "column_3",
        "column_4",
        "Area (sqft)",
    ]


def test_safe_column_names_collapse_whitespace_and_truncate() -> None:
    names = safe_column_names(["  Net   Price \n", "x" * 100])
    assert names[0] == "Net Price"
    assert len(names[1]) == 63


def test_safe_column_names_dedupe_after_truncation() -> None:
    names = safe_column_names(["a" * 70, "a" * 80])
    assert len(set(names)) == 2
    assert all(len(n) <= 63 for n in names)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["1", "2", "-3", None, ""], "integer"),
        (["1.5", "2", "-0.25", "1e3"], "decimal"),
        (["true", "False", "YES", "no"], "boolean"),
        (["2026-01-31", "2025-12-01"], "date"),
        (["2026-01-31 10:15", "2026-01-31T09:00:00"], "datetime"),
        (["31/01/2026", "15/12/2025"], "date"),
        (["hello", "world"], "string"),
        ([None, ""], "string"),
        (["007", "012"], "string"),  # leading zeros are identifiers, not numbers
    ],
)
def test_infer_type(values: list[str | None], expected: str) -> None:
    assert infer_type(values).type == expected


def test_day_first_date_format_detected() -> None:
    result = infer_type(["31/01/2026", "15/12/2025"])
    assert result.format == "%d/%m/%Y"
    assert result.warnings == []


def test_month_first_date_format_detected() -> None:
    assert infer_type(["01/31/2026", "12/15/2025"]).format == "%m/%d/%Y"


def test_ambiguous_slash_dates_assume_day_first_with_warning() -> None:
    result = infer_type(["01/02/2026", "03/04/2026"])
    assert result.type == "date"
    assert result.format == "%d/%m/%Y"
    assert "day/month" in result.warnings[0]


def test_mixed_numbers_and_text_kept_as_text() -> None:
    result = infer_type(["1200", "approx 900", "1100"])
    assert result.type == "string"
    assert result.warnings == ["Mixed numbers and text: kept as text"]
