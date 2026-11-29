import json

import httpx
import pytest
from storey_agent.schemas import tool_definitions

from storey_api.llm import LiteLLMModel, ModelUnavailable


async def test_litellm_client_parses_openai_tool_calls() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer secret"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "describe_model",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 9, "completion_tokens": 2},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    model = LiteLLMModel("http://litellm/v1", "secret", "local-small", client)
    turn = await model.complete([{"role": "user", "content": "sales"}], tool_definitions())
    assert turn.tool_calls[0].name == "describe_model"
    assert turn.prompt_tokens == 9 and turn.completion_tokens == 2
    assert seen["model"] == "local-small"
    assert seen["temperature"] == 0
    assert seen["tool_choice"] == "auto"
    await client.aclose()


async def test_answer_only_turn_omits_tool_fields() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "AED 1m"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    model = LiteLLMModel("http://litellm/v1", "secret", "local-small", client)
    turn = await model.complete([{"role": "user", "content": "answer"}], [])
    assert turn.content == "AED 1m"
    assert "tools" not in seen and "tool_choice" not in seen
    await client.aclose()


async def test_litellm_errors_are_generic() -> None:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(500, text="provider secret error"))
    )
    model = LiteLLMModel("http://litellm/v1", "secret", "local-small", client)
    with pytest.raises(ModelUnavailable, match="assistant is unavailable"):
        await model.complete([], [])
    await client.aclose()
