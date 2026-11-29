"""Read-only tools over a frozen publication extract (ADR 0017)."""

import re
from typing import Any

from storey_agent.loop import AgentFailure
from storey_agent.schemas import Provenance, ToolResult

IDENTIFIER_PARTS = re.compile(r"[^a-z0-9]+")


def _identifier(value: str) -> str:
    return IDENTIFIER_PARTS.sub("_", value.casefold()).strip("_")


class PublishedTools:
    def __init__(self, extract: dict[str, Any]) -> None:
        self._extract = extract
        chat = extract.get("chat")
        sources = chat.get("sources") if isinstance(chat, dict) else None
        if not isinstance(sources, list):
            sources = []
        self._sources = {
            source["id"]: source
            for source in sources
            if isinstance(source, dict) and isinstance(source.get("id"), str)
        }

    @property
    def vocabulary(self) -> tuple[str, ...]:
        values: list[str] = []
        for source in self._sources.values():
            values.extend([source.get("label", ""), *source.get("measures", [])])
            values.extend(source.get("dimensions", []))
        return tuple(value for value in values if isinstance(value, str) and value)

    def _source(self, source_id: str) -> dict[str, Any]:
        source = self._sources.get(source_id)
        if source is not None:
            return source

        # Smaller local models sometimes translate an opaque id into the unique
        # display label or measure name. Resolve only an unambiguous catalogue
        # alias. This remains fail-closed and cannot expand publication scope.
        alias = _identifier(source_id)
        matches = [
            candidate
            for candidate in self._sources.values()
            if alias
            in {
                _identifier(str(candidate.get("label", ""))),
                *(_identifier(str(item)) for item in candidate.get("measures", [])),
            }
        ]
        if len(matches) == 1:
            return matches[0]
        raise AgentFailure("That data series is not available in this published dashboard.")

    @staticmethod
    def _filter_key(source: dict[str, Any], requested: str) -> str:
        keys = source.get("filter_keys", [])
        if requested in keys:
            return requested
        alias = _identifier(requested)
        labels = source.get("filter_labels", {})
        matches = [
            str(key) for key in keys if alias and _identifier(str(labels.get(key, ""))) == alias
        ]
        if len(matches) == 1:
            return matches[0]
        source_names = {
            _identifier(str(source.get("label", ""))),
            *(_identifier(str(item)) for item in source.get("measures", [])),
        }
        if "all" in keys and alias in source_names:
            return "all"
        raise AgentFailure("That filter choice is not available in this published dashboard.")

    def _result(self, source: dict[str, Any], filter_key: str, limit: int) -> ToolResult:
        page = self._extract.get("pages", {}).get(source["page_id"])
        if not isinstance(page, dict):
            raise AgentFailure("That filter choice is not available in this published dashboard.")
        filter_key = self._filter_key(source, filter_key)
        result = page.get("results", {}).get(filter_key, {}).get(source["id"])
        if not isinstance(result, dict):
            raise AgentFailure("That data series is not available for this filter choice.")
        if result.get("hidden"):
            raise AgentFailure("That result is hidden to protect privacy.")
        if "error" in result:
            raise AgentFailure("That published data series is unavailable.")
        columns = result.get("columns")
        rows = result.get("rows")
        if not isinstance(columns, list) or not isinstance(rows, list):
            raise AgentFailure("That published data series is unavailable.")
        filter_label = source.get("filter_labels", {}).get(filter_key, "All")
        formats = page.get("formats", {}).get(source["id"], {})
        if not isinstance(formats, dict):
            formats = {}
        provenance = Provenance(
            source_id=source["id"],
            label=source["label"],
            measures=list(source.get("measures", [])),
            dimensions=list(source.get("dimensions", [])),
            filters=[] if filter_key == "all" else [str(filter_label)],
        )
        return ToolResult(
            data={
                "columns": columns,
                "rows": rows[:limit],
                "filter": filter_label,
                "formats": formats,
            },
            provenance=provenance,
        )

    async def execute(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        if name == "describe_model":
            sources = [
                {
                    "id": source["id"],
                    "label": source["label"],
                    "measures": source.get("measures", []),
                    "dimensions": source.get("dimensions", []),
                    "filters": source.get("filter_labels", {}),
                }
                for source in self._sources.values()
            ]
            return ToolResult(data={"sources": sources})
        if name == "query_metric":
            source = self._source(str(arguments["source_id"]))
            return self._result(source, str(arguments["filter_key"]), int(arguments["limit"]))
        if name == "render_chart":
            source = self._source(str(arguments["source_id"]))
            result = self._result(source, str(arguments["filter_key"]), 500)
            return ToolResult(
                data={
                    "type": arguments["chart_type"],
                    "title": source["label"],
                    **result.data,
                },
                provenance=result.provenance,
            )
        if name == "search_verified_examples":
            return ToolResult(data={"examples": []})
        if name == "compute_formula":
            return ToolResult(
                data={
                    "available": False,
                    "message": "Formula preview is unavailable in published chat.",
                }
            )
        raise AgentFailure("The assistant requested an unavailable tool.")
