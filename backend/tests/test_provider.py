"""Exercise Gemini's wire adapter without sending user data to a provider."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.agent import provider
from app.mcp.tools import TOOLS


@pytest.mark.parametrize("mode", ["valid", "bad_args", "outage"])
def test_gemini_wire(monkeypatch, mode):
    config = SimpleNamespace(
        gemini_model="test-model", gemini_api_key=SecretStr("test-key")
    )

    def respond(request):
        assert request.url.path.endswith("/models/test-model:generateContent")
        assert request.headers["x-goog-api-key"] == "test-key"
        payload = json.loads(request.content)
        assert "test-key" not in request.content.decode()
        tools = {
            item["name"]: item for item in payload["tools"][0]["functionDeclarations"]
        }
        assert not {"place_order", "cancel_order"} & tools.keys()
        assert "$ref" not in json.dumps(tools)
        assert (
            "request_id"
            not in tools["add_to_cart"]["parametersJsonSchema"]["properties"]
        )
        assert "restaurant_id" in tools["get_menu"]["parametersJsonSchema"]["required"]
        if mode == "outage":
            return httpx.Response(503)
        args = [] if mode == "bad_args" else {"query": "dosa"}
        call = {"functionCall": {"name": "search_restaurants", "args": args}}
        return httpx.Response(
            200, json={"candidates": [{"content": {"role": "model", "parts": [call]}}]}
        )

    original = httpx.AsyncClient
    monkeypatch.setattr(
        provider.httpx,
        "AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(respond), **kw),
    )
    tools = provider.declarations([spec.tool(name) for name, spec in TOOLS.items()])
    contents = [{"role": "user", "parts": [{"text": "find dosa"}]}]
    call = provider.decide(config, tools, contents)
    if mode == "valid":
        assert asyncio.run(call) == {
            "name": "search_restaurants",
            "args": {"query": "dosa"},
        }
        assert contents[-1]["role"] == "model"
    else:
        with pytest.raises(provider.ProviderFailure):
            asyncio.run(call)


def test_generic_filters_preserve_named_search_and_limits():
    from app.agent.runtime import search_args

    filters = {
        "query": "Jain lunch",
        "max_price_paise": 12345,
        "exclude_allergens": ["soy"],
    }
    assert search_args(filters, {"diet": "jain"}) == {
        "max_price_paise": 12345,
        "exclude_allergens": ["soy"],
    }
    assert search_args({"query": "Jain Kitchen"}, {"diet": "jain"}) == {
        "query": "Jain Kitchen"
    }
    assert search_args({"cuisine": "dessert"}, {}) == {"cuisine": "Desserts"}
    assert search_args({"max_total_paise": 350}, {"max_total_paise": 35000}) == {
        "max_total_paise": 35000
    }
