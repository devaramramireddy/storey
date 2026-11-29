from typing import Any

import pytest
from storey_agent import AgentFailure, PublishedTools

EXTRACT: dict[str, Any] = {
    "version": 1,
    "k": 5,
    "chat": {
        "sources": [
            {
                "id": "b1",
                "page_id": "p1",
                "label": "Deals by type",
                "measures": ["Deals"],
                "dimensions": ["unit_type"],
                "filter_keys": ["all", "f1=v0"],
                "filter_labels": {"all": "All", "f1=v0": "Villa"},
            },
            {
                "id": "k1",
                "page_id": "p1",
                "label": "Private KPI",
                "measures": ["Revenue"],
                "dimensions": [],
                "filter_keys": ["all"],
                "filter_labels": {"all": "All"},
            },
        ]
    },
    "pages": {
        "p1": {
            "formats": {
                "b1": {"Deals": {"format": "number", "currency": None}},
                "k1": {"Revenue": {"format": "currency", "currency": "AED"}},
            },
            "results": {
                "all": {
                    "b1": {
                        "columns": ["unit_type", "Deals"],
                        "rows": [["Villa", 8], ["Townhouse", 7]],
                    },
                    "k1": {"hidden": True},
                },
                "f1=v0": {"b1": {"columns": ["unit_type", "Deals"], "rows": [["Villa", 8]]}},
            },
        }
    },
}


async def test_describe_and_query_return_only_catalogued_frozen_data() -> None:
    tools = PublishedTools(EXTRACT)
    described = await tools.execute("describe_model", {})
    assert described.data["sources"][0] == {
        "id": "b1",
        "label": "Deals by type",
        "measures": ["Deals"],
        "dimensions": ["unit_type"],
        "filters": {"all": "All", "f1=v0": "Villa"},
    }
    result = await tools.execute(
        "query_metric", {"source_id": "b1", "filter_key": "f1=v0", "limit": 100}
    )
    assert result.data["rows"] == [["Villa", 8]]
    assert result.data["formats"] == {"Deals": {"format": "number", "currency": None}}
    assert result.provenance is not None
    assert result.provenance.filters == ["Villa"]
    assert set(tools.vocabulary) >= {"Deals by type", "Deals", "unit_type"}


async def test_unknown_sources_and_filter_combinations_fail_closed() -> None:
    tools = PublishedTools(EXTRACT)
    with pytest.raises(AgentFailure, match="not available"):
        await tools.execute(
            "query_metric", {"source_id": "other", "filter_key": "all", "limit": 100}
        )
    with pytest.raises(AgentFailure, match="filter choice"):
        await tools.execute(
            "query_metric", {"source_id": "b1", "filter_key": "f2=secret", "limit": 100}
        )


async def test_unique_model_friendly_aliases_stay_inside_the_catalogue() -> None:
    result = await PublishedTools(EXTRACT).execute(
        "query_metric", {"source_id": "deals_by_type", "filter_key": "villa", "limit": 100}
    )
    assert result.data["rows"] == [["Villa", 8]]
    assert result.provenance is not None
    assert result.provenance.source_id == "b1"

    unfiltered = await PublishedTools(EXTRACT).execute(
        "query_metric", {"source_id": "deals", "filter_key": "Deals", "limit": 100}
    )
    assert unfiltered.data["rows"] == [["Villa", 8], ["Townhouse", 7]]


async def test_ambiguous_measure_alias_fails_closed() -> None:
    extract: dict[str, Any] = {
        **EXTRACT,
        "chat": {
            "sources": [
                *EXTRACT["chat"]["sources"],
                {
                    "id": "b2",
                    "page_id": "p1",
                    "label": "Deals by month",
                    "measures": ["Deals"],
                    "dimensions": ["month"],
                    "filter_keys": ["all"],
                    "filter_labels": {"all": "All"},
                },
            ]
        },
    }
    with pytest.raises(AgentFailure, match="not available"):
        await PublishedTools(extract).execute(
            "query_metric", {"source_id": "deals", "filter_key": "all", "limit": 100}
        )


async def test_hidden_results_never_reach_the_agent() -> None:
    with pytest.raises(AgentFailure, match="hidden to protect privacy"):
        await PublishedTools(EXTRACT).execute(
            "query_metric", {"source_id": "k1", "filter_key": "all", "limit": 100}
        )


async def test_published_scope_formula_and_verified_tools_are_safe_placeholders() -> None:
    tools = PublishedTools(EXTRACT)
    formula = await tools.execute("compute_formula", {"formula": "=SUM([price])"})
    verified = await tools.execute("search_verified_examples", {"question": "sales"})
    assert formula.data["available"] is False
    assert verified.data == {"examples": []}


async def test_chart_uses_the_same_frozen_result() -> None:
    chart = await PublishedTools(EXTRACT).execute(
        "render_chart",
        {"source_id": "b1", "filter_key": "all", "chart_type": "bar"},
    )
    assert chart.data == {
        "type": "bar",
        "title": "Deals by type",
        "columns": ["unit_type", "Deals"],
        "rows": [["Villa", 8], ["Townhouse", 7]],
        "filter": "All",
        "formats": {"Deals": {"format": "number", "currency": None}},
    }
