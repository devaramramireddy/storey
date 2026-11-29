"""Formulas compiled to SQLGlot and executed on DuckDB: we test behaviour, not SQL text."""

from datetime import date
from typing import Any

import duckdb
import pytest
from sqlglot import exp

from storey_formula.check import Field, check
from storey_formula.compile import to_sql_expr
from storey_formula.parser import parse

WEIRD = 'we"ird]na;me --'

COLUMNS: dict[str, tuple[str, str]] = {
    "Price": ("price", "number"),
    "Units": ("units", "number"),
    "Status": ("status", "string"),
    "City": ("city", "string"),
    "Sold": ("sold", "boolean"),
    "D": ("d", "date"),
    WEIRD: (WEIRD, "number"),
    "السعر": ("السعر", "number"),
}


@pytest.fixture(scope="module")
def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute(
        f"CREATE TABLE t (price DOUBLE, units INTEGER, status VARCHAR, city VARCHAR, "
        f'sold BOOLEAN, d DATE, "{WEIRD.replace(chr(34), chr(34) * 2)}" DOUBLE, "السعر" DOUBLE)'
    )
    c.execute(
        """INSERT INTO t VALUES
        (10.0, 2, 'Sold', 'Dubai', true, DATE '2026-01-15', 1, 100),
        (5.0, 0, 'Open', 'Abu Dhabi', false, DATE '2025-12-01', 2, 200),
        (NULL, NULL, NULL, ' Sharjah ', NULL, NULL, 3, 300)"""
    )
    c.execute("CREATE TABLE empty_prices AS SELECT * FROM t WHERE price IS NULL")
    return c


MEASURES: dict[str, str] = {"Total": "SUM([Price])", "Deals": "COUNT([Status])"}


def schema(name: str) -> Field | None:
    for key, (_, ftype) in COLUMNS.items():
        if key.lower() == name.lower():
            return Field(key, "column", ftype)  # type: ignore[arg-type]
    for key in MEASURES:
        if key.lower() == name.lower():
            return Field(key, "measure", "number")
    return None


def resolve(name: str) -> exp.Expression:
    for key, (column, _) in COLUMNS.items():
        if key.lower() == name.lower():
            return exp.column(column, quoted=True)
    for key, formula in MEASURES.items():
        if key.lower() == name.lower():
            return to_sql_expr(parse(formula), resolve)
    raise KeyError(name)


def run(con: duckdb.DuckDBPyConnection, formula: str, table: str = "t") -> list[Any]:
    node = parse(formula)
    check(node, schema)  # every formula we run must also type-check
    sql = exp.select(to_sql_expr(node, resolve).as_("r")).from_(table).sql(dialect="duckdb")
    return [row[0] for row in con.execute(sql).fetchall()]


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("SUM([Price])", [15.0]),
        ("AVERAGE([Price])", [7.5]),
        ("COUNT([Price])", [2]),
        ("COUNTDISTINCT([City])", [3]),
        ("MEDIAN([Price])", [7.5]),
        ("MIN([Price])", [5.0]),
        ("MAX([D])", [date(2026, 1, 15)]),
        ("[Total] / [Deals]", [7.5]),
        ("DIVIDE([Total], [Deals])", [7.5]),
        ("ROUND(SUM([Price]) / 3, 2)", [5.0]),
    ],
)
def test_aggregates(con: duckdb.DuckDBPyConnection, formula: str, expected: list[Any]) -> None:
    assert run(con, formula) == expected


def test_sum_of_only_blanks_is_blank(con: duckdb.DuckDBPyConnection) -> None:
    assert run(con, "SUM([Price])", "empty_prices") == [None]


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("DIVIDE([Price], [Units])", [5.0, None, None]),
        ('IF([Status]="Sold", [Price], 0)', [10.0, 0, 0]),
        ('IF([Price] > 6, "big")', ["big", None, None]),
        ('IFS([Price] > 6, "big", [Price] > 1, "small")', ["big", "small", None]),
        ("AND([Sold], [Price] > 6)", [True, False, None]),
        ("OR([Sold], [Price] > 6)", [True, False, None]),
        ("NOT([Sold])", [False, True, None]),
        ("ISBLANK([Price])", [False, False, True]),
        ("ROUND(2.345, 2) + 0 * [Units]", [2.35, 2.35, None]),
        ("ABS(-[Price])", [10.0, 5.0, None]),
        ("MIN([Price], [Units])", [2.0, 0.0, None]),
        ("MAX([Price], 7)", [10.0, 7.0, 7.0]),
        ('CONCAT([City], "-", [Status])', ["Dubai-Sold", "Abu Dhabi-Open", " Sharjah -"]),
        ("LEFT([City], 3)", ["Dub", "Abu", " Sh"]),
        ("RIGHT([City], 2)", ["ai", "bi", "h "]),
        ("UPPER([City])", ["DUBAI", "ABU DHABI", " SHARJAH "]),
        ("LOWER([Status])", ["sold", "open", None]),
        ("TRIM([City])", ["Dubai", "Abu Dhabi", "Sharjah"]),
        ("LEN([City])", [5, 9, 9]),
        ("YEAR([D])", [2026, 2025, None]),
        ("QUARTER([D])", [1, 4, None]),
        ("MONTH([D])", [1, 12, None]),
        ("DAY([D])", [15, 1, None]),
        ('DATEDIFF([D], [D], "day")', [0, 0, None]),
        ('DATEDIFF([D], TODAY(), "year") >= 0', [True, True, None]),
        ("[Price] * 2 - -1", [21.0, 11.0, None]),
        ("1 + 2 * 3 - [Units] / 2", [6.0, 7.0, None]),
    ],
)
def test_row_level(con: duckdb.DuckDBPyConnection, formula: str, expected: list[Any]) -> None:
    assert run(con, formula) == expected


def test_today_is_a_date(con: duckdb.DuckDBPyConnection) -> None:
    assert run(con, "TODAY()")[0] == date.today()


def test_hostile_column_names_are_quoted(con: duckdb.DuckDBPyConnection) -> None:
    assert run(con, '[we"ird]]na;me --] * 2') == [2.0, 4.0, 6.0]
    assert run(con, "SUM([السعر])") == [600.0]


def test_hostile_string_literals_are_escaped(con: duckdb.DuckDBPyConnection) -> None:
    assert run(con, 'IF([Status] = "it\'s ""x""; DROP TABLE t; --", 1, 0)') == [0, 0, 0]
    assert run(con, "COUNT([City])") == [3]  # table still there


def test_plain_division_by_zero_is_blank(con: duckdb.DuckDBPyConnection) -> None:
    """M1.3 review I3: '/' behaves like DIVIDE, never inf."""
    assert run(con, "[Price] / [Units]") == [5.0, None, None]
    assert run(con, "1 / 0 + [Units] * 0") == [None, None, None]
