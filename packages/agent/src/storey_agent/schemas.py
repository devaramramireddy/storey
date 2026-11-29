"""Validated messages, tools and answer provenance for Storey's agent."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ToolName = Literal[
    "describe_model",
    "query_metric",
    "search_verified_examples",
    "compute_formula",
    "render_chart",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DescribeModelArgs(StrictModel):
    pass


class QueryMetricArgs(StrictModel):
    source_id: str = Field(
        min_length=1,
        max_length=80,
        description="Copy the exact source id returned by describe_model.",
    )
    filter_key: str = Field(
        default="all",
        min_length=1,
        max_length=500,
        description="Copy an exact filter key returned by describe_model, or use all.",
    )
    limit: int = Field(default=100, ge=1, le=500)


class SearchVerifiedExamplesArgs(StrictModel):
    question: str = Field(min_length=1, max_length=2_000)
    limit: int = Field(default=3, ge=1, le=5)


class ComputeFormulaArgs(StrictModel):
    formula: str = Field(min_length=1, max_length=2_000)
    dataset: str | None = Field(default=None, max_length=120)


class RenderChartArgs(StrictModel):
    source_id: str = Field(
        min_length=1,
        max_length=80,
        description="Copy the exact source id returned by describe_model.",
    )
    chart_type: Literal["bar", "line", "table"] = "bar"
    filter_key: str = Field(
        default="all",
        min_length=1,
        max_length=500,
        description="Copy an exact filter key returned by describe_model, or use all.",
    )


ARGUMENT_MODELS: dict[str, type[StrictModel]] = {
    "describe_model": DescribeModelArgs,
    "query_metric": QueryMetricArgs,
    "search_verified_examples": SearchVerifiedExamplesArgs,
    "compute_formula": ComputeFormulaArgs,
    "render_chart": RenderChartArgs,
}


class ToolCall(StrictModel):
    id: str = Field(min_length=1, max_length=200)
    name: ToolName
    arguments: dict[str, Any]


class ModelTurn(StrictModel):
    content: str | None = Field(default=None, max_length=20_000)
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=5)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)


class Provenance(StrictModel):
    source_id: str
    label: str
    measures: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    time_range: str | None = None


class ToolResult(StrictModel):
    data: Any
    provenance: Provenance | None = None


class AgentAnswer(StrictModel):
    answer: str
    status: Literal["exploratory", "refused"]
    refusal_code: Literal["off_topic", "individual", "causal", "injection"] | None = None
    provenance: list[Provenance] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0


def tool_definitions() -> list[dict[str, Any]]:
    descriptions = {
        "describe_model": "List the aggregate data series available in the current scope.",
        "query_metric": "Read one approved aggregate series from the current scope.",
        "search_verified_examples": "Find verified examples similar to the question.",
        "compute_formula": "Preview a formula without saving it.",
        "render_chart": "Create a chart specification from an approved aggregate series.",
    }
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": descriptions[name],
                "parameters": model.model_json_schema(),
            },
        }
        for name, model in ARGUMENT_MODELS.items()
    ]
