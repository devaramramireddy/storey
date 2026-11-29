import pytest

from storey_formula.check import Field, check
from storey_formula.errors import FormulaError
from storey_formula.parser import parse

FIELDS = {
    f.name.lower(): f
    for f in [
        Field("Price", "column", "number"),
        Field("Units", "column", "number"),
        Field("Status", "column", "string"),
        Field("City", "column", "string"),
        Field("Sold", "column", "boolean"),
        Field("Txn Date", "column", "date"),
        Field("Listed At", "column", "datetime"),
        Field("Net Revenue", "measure", "number"),
        Field("Units Sold", "measure", "number"),
    ]
}


def schema(name: str) -> Field | None:
    return FIELDS.get(name.lower())


def kind_type(text: str) -> tuple[str, str]:
    result = check(parse(text), schema)
    return result.kind, result.type


def error(text: str) -> FormulaError:
    with pytest.raises(FormulaError) as info:
        check(parse(text), schema)
    return info.value


def test_measure_ratio_from_spec() -> None:
    assert kind_type("=[Net Revenue] / [Units Sold]") == ("measure", "number")


def test_if_column_from_spec() -> None:
    result = check(parse('=IF([Status]="Sold", [Price], 0)'), schema)
    assert (result.kind, result.type) == ("column", "number")
    assert result.columns == {"Status", "Price"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("SUM([Price])", ("measure", "number")),
        ("AVERAGE([Price]) * 2", ("measure", "number")),
        ("COUNT([City])", ("measure", "number")),
        ("COUNTDISTINCT([City])", ("measure", "number")),
        ("MEDIAN([Price])", ("measure", "number")),
        ("MIN([Txn Date])", ("measure", "date")),
        ("MIN([Price], [Units])", ("column", "number")),
        ("MAX([Price], 0)", ("column", "number")),
        ("DIVIDE(SUM([Price]), SUM([Units]))", ("measure", "number")),
        ("ROUND([Price], 2)", ("column", "number")),
        ("ABS(-[Price])", ("column", "number")),
        ('IFS([Price] > 10, "high", [Price] > 5, "mid")', ("column", "string")),
        ("AND([Sold], [Price] > 0)", ("column", "boolean")),
        ("NOT(ISBLANK([City]))", ("column", "boolean")),
        ('CONCAT([City], " - ", [Status])', ("column", "string")),
        ("LEFT([City], 3)", ("column", "string")),
        ("LEN(TRIM(UPPER([City])))", ("column", "number")),
        ("YEAR([Txn Date])", ("column", "number")),
        ("QUARTER([Listed At])", ("column", "number")),
        ('DATEDIFF([Txn Date], TODAY(), "month")', ("column", "number")),
        ("TODAY()", ("column", "date")),
        ("SUM([Price]) / [Units Sold]", ("measure", "number")),
    ],
)
def test_kinds_and_types(text: str, expected: tuple[str, str]) -> None:
    assert kind_type(text) == expected


def test_bare_column_in_measure_is_an_error_spanning_the_column() -> None:
    err = error("[Price] + SUM([Price])")
    assert (
        "[Price] is a column; in a measure wrap it in an aggregate such as SUM([Price])"
        in err.message
    )
    assert (err.start, err.end) == (0, 7)


def test_nested_aggregates_are_errors() -> None:
    assert "inside another aggregate" in error("SUM(SUM([Price]))").message


def test_measure_inside_aggregate_is_an_error() -> None:
    assert "[Net Revenue] is a measure" in error("SUM([Net Revenue])").message


def test_unknown_reference() -> None:
    err = error("[Prise] * 2")
    assert err.message == "There is no column or measure called [Prise]"
    assert (err.start, err.end) == (0, 7)


def test_unknown_function_suggests_closest() -> None:
    assert error("SUMM([Price])").message == "SUMM is not a function. Did you mean SUM?"


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("ROUND()", "ROUND needs"),
        ("LEFT([City])", "LEFT needs"),
        ("TODAY(1)", "TODAY takes no"),
        ('"a" + 1', "needs numbers"),
        ("IF(1, 2, 3)", "condition"),
        ("YEAR([City])", "needs a date"),
        ('IF([Sold], 1, "x")', "same kind"),
        ("IFS([Sold], 1, [Sold])", "pairs"),
        ('DATEDIFF([Txn Date], TODAY(), "week")', '"day", "month" or "year"'),
        ("DATEDIFF([Txn Date], TODAY(), [City])", "text in quotes"),
        ("[City] > 1", "compare"),
    ],
)
def test_type_errors(text: str, fragment: str) -> None:
    assert fragment in error(text).message


def test_case_insensitive_names() -> None:
    assert kind_type("sum([price])") == ("measure", "number")


def test_measures_used_are_reported() -> None:
    result = check(parse("[Net Revenue] / [Units Sold]"), schema)
    assert result.measures == {"Net Revenue", "Units Sold"}
    assert result.columns == set()
