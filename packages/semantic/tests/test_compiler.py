import polars as pl
import pytest

from storey_semantic.compiler import QueryError, compile_query, preview_rows, preview_value
from storey_semantic.executor import executor_for
from storey_semantic.model import CalculatedColumn, Measure, SemanticModel
from storey_semantic.query import DimensionRef, Filter, SemanticQuery


def run(model: SemanticModel, query: SemanticQuery) -> tuple[list[str], list[tuple[object, ...]]]:
    compiled = compile_query(model, query)
    result = executor_for(model).run(compiled.sql)
    return result.columns, result.rows


def test_validate_reports_no_errors(model: SemanticModel) -> None:
    assert model.validate() == []


def test_total_matches_polars(model: SemanticModel, transactions_df: pl.DataFrame) -> None:
    _, rows = run(model, SemanticQuery(dataset="Transactions", measures=["Total Sales", "Deals"]))
    sold = transactions_df.filter(pl.col("status") == "Sold")["price_aed"].sum()
    assert rows == [(float(sold), transactions_df.height)]


def test_group_by_month_with_sort_and_limit(
    model: SemanticModel, transactions_df: pl.DataFrame
) -> None:
    query = SemanticQuery(
        dataset="Transactions",
        measures=["Deals"],
        dimensions=[DimensionRef("txn_date", "month")],
        sort=[("txn_date (month)", "asc")],
        limit=3,
    )
    columns, rows = run(model, query)
    assert columns == ["txn_date (month)", "Deals"]
    expected = (
        transactions_df.group_by(pl.col("txn_date").dt.truncate("1mo"))
        .len()
        .sort("txn_date")
        .head(3)
    )
    assert [r[1] for r in rows] == expected["len"].to_list()
    assert str(rows[0][0]).startswith("2023-01-01")


def test_many_to_one_dimension(
    model: SemanticModel, transactions_df: pl.DataFrame, projects_df: pl.DataFrame
) -> None:
    query = SemanticQuery(
        dataset="Transactions",
        measures=["Deals"],
        dimensions=[DimensionRef("Projects.community")],
        sort=[("Projects.community", "asc")],
    )
    _, rows = run(model, query)
    expected = (
        transactions_df.join(projects_df, on="project_id")
        .group_by("community")
        .len()
        .sort("community")
    )
    assert rows == list(
        zip(expected["community"].to_list(), expected["len"].to_list(), strict=True)
    )


def test_fan_out_is_refused(model: SemanticModel) -> None:
    query = SemanticQuery(
        dataset="Projects", measures=["Project count"], dimensions=[DimensionRef("Leads.source")]
    )
    with pytest.raises(QueryError, match="double-count"):
        compile_query(model, query)


def test_filters_where_and_having(model: SemanticModel, transactions_df: pl.DataFrame) -> None:
    query = SemanticQuery(
        dataset="Transactions",
        measures=["Deals"],
        dimensions=[DimensionRef("unit_type")],
        filters=[
            Filter("bedrooms", "gte", [2]),
            Filter("txn_date", "between", ["2025-01-01", "2025-12-31"]),
            Filter("Deals", "gt", [100]),
        ],
        sort=[("unit_type", "asc")],
    )
    _, rows = run(model, query)
    expected = (
        transactions_df.filter(
            (pl.col("bedrooms") >= 2)
            & pl.col("txn_date").is_between(pl.date(2025, 1, 1), pl.date(2025, 12, 31))
        )
        .group_by("unit_type")
        .len()
        .filter(pl.col("len") > 100)
        .sort("unit_type")
    )
    assert rows == list(
        zip(expected["unit_type"].to_list(), expected["len"].to_list(), strict=True)
    )


@pytest.mark.parametrize(
    ("flt", "count_expr"),
    [
        (
            Filter("unit_type", "in", ["Villa", "Townhouse"]),
            pl.col("unit_type").is_in(["Villa", "Townhouse"]),
        ),
        (Filter("unit_type", "not_in", ["Villa"]), pl.col("unit_type") != "Villa"),
        (Filter("status", "neq", ["Sold"]), pl.col("status") != "Sold"),
        (
            Filter("buyer_nationality", "contains", ["united"]),
            pl.col("buyer_nationality").str.to_lowercase().str.contains("united"),
        ),
        (Filter("Is sold", "eq", [True]), pl.col("status") == "Sold"),
    ],
)
def test_filter_operators(
    model: SemanticModel, transactions_df: pl.DataFrame, flt: Filter, count_expr: pl.Expr
) -> None:
    _, rows = run(model, SemanticQuery(dataset="Transactions", measures=["Deals"], filters=[flt]))
    assert rows == [(transactions_df.filter(count_expr).height,)]


def test_dimensions_without_measures_are_distinct(model: SemanticModel) -> None:
    _, rows = run(
        model,
        SemanticQuery(
            dataset="Transactions",
            dimensions=[DimensionRef("unit_type")],
            sort=[("unit_type", "asc")],
        ),
    )
    assert rows == [("Apartment",), ("Townhouse",), ("Villa",)]


@pytest.mark.parametrize(
    ("query", "message"),
    [
        (SemanticQuery(dataset="Nope", measures=["Deals"]), "no dataset"),
        (SemanticQuery(dataset="Transactions", measures=["Nope"]), "no measure"),
        (SemanticQuery(dataset="Transactions", measures=["txn_id"]), "not a measure"),
        (SemanticQuery(dataset="Transactions", dimensions=[DimensionRef("Deals")]), "measure"),
        (
            SemanticQuery(dataset="Transactions", dimensions=[DimensionRef("unit_type", "month")]),
            "date",
        ),
        (SemanticQuery(dataset="Transactions", measures=["Deals"], sort=[("x", "asc")]), "sort"),
        (
            SemanticQuery(
                dataset="Transactions",
                measures=["Deals"],
                filters=[Filter("bedrooms", "between", [1])],
            ),
            "two values",
        ),
    ],
)
def test_query_errors(model: SemanticModel, query: SemanticQuery, message: str) -> None:
    with pytest.raises(QueryError, match=message):
        compile_query(model, query)


def test_limit_is_capped() -> None:
    with pytest.raises(ValueError):
        SemanticQuery(dataset="x", measures=["y"], limit=10_001)


def test_preview_rows_for_a_column_formula(model: SemanticModel) -> None:
    compiled = preview_rows(model, "Transactions", "DIVIDE([price_aed], [area_sqft])")
    result = executor_for(model).run(compiled.sql)
    assert result.columns[-1] == "Result"
    assert {"price_aed", "area_sqft"} <= set(result.columns)
    assert len(result.rows) == 10


def test_preview_value_for_a_measure(model: SemanticModel) -> None:
    compiled = preview_value(model, "Transactions", "SUM([price_aed]) / COUNT([txn_id])")
    [row] = executor_for(model).run(compiled.sql).rows
    assert isinstance(row[0], float)


def test_cycles_are_reported() -> None:
    from storey_semantic.model import Column, Dataset

    ds = Dataset(
        "d",
        "D",
        "/x.parquet",
        [Column("a", "number")],
        calculated=[CalculatedColumn("b", "[c] + 1"), CalculatedColumn("c", "[b] + 1")],
        measures=[Measure("m", "SUM([b])")],
    )
    errors = SemanticModel([ds], []).validate()
    assert any("refers to itself" in e.message for e in errors)


def test_kind_mismatch_and_duplicates_are_reported() -> None:
    from storey_semantic.model import Column, Dataset

    ds = Dataset(
        "d",
        "D",
        "/x.parquet",
        [Column("a", "number")],
        calculated=[CalculatedColumn("bad calc", "SUM([a])"), CalculatedColumn("A", "1")],
        measures=[Measure("bad measure", "[a] + 1")],
    )
    messages = " | ".join(e.message for e in SemanticModel([ds], []).validate())
    assert "calculated column can't use aggregates" in messages
    assert "measure needs an aggregate" in messages
    assert "already used" in messages
