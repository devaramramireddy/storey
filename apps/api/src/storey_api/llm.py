"""OpenAI-compatible LiteLLM client used by the bounded Storey agent (LLM-1)."""

import json
from functools import lru_cache
from typing import Any

import httpx
from storey_agent import ModelTurn, ToolCall

from storey_api.config import get_settings


class ModelUnavailable(RuntimeError):
    pass


class LiteLLMModel:
    def __init__(
        self,
        url: str,
        api_key: str,
        model: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._key = api_key
        self._model = model
        self._client = client or httpx.AsyncClient()

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelTurn:
        try:
            body: dict[str, Any] = {
                "model": self._model,
                "messages": messages,
                "temperature": 0,
                "max_tokens": 600,
            }
            if tools:
                body.update({"tools": tools, "tool_choice": "auto"})
            response = await self._client.post(
                f"{self._url}/chat/completions",
                headers={"Authorization": f"Bearer {self._key}"},
                json=body,
                timeout=30.0,
            )
            response.raise_for_status()
            payload = response.json()
            message = payload["choices"][0]["message"]
            usage = payload.get("usage") or {}
            calls = []
            for raw in message.get("tool_calls") or []:
                function = raw["function"]
                arguments = json.loads(function.get("arguments") or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("tool arguments are not an object")
                calls.append(ToolCall(id=raw["id"], name=function["name"], arguments=arguments))
            return ModelTurn(
                content=message.get("content"),
                tool_calls=calls,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
            )
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelUnavailable("The data assistant is unavailable. Try again shortly.") from exc


@lru_cache
def get_chat_model() -> LiteLLMModel:
    settings = get_settings()
    return LiteLLMModel(
        settings.litellm_url,
        settings.litellm_master_key,
        settings.chat_model,
    )
