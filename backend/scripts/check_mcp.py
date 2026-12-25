"""Official SDK smoke test. Only use against a simulated Twiggy deployment."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

REQUIRED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
EXTRA = {"update_cart_item", "remove_from_cart", "clear_cart"}


async def issue(base: str, city: str = "Bengaluru") -> str:
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        res = await client.post(
            base + "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": city, "budget": 500},
        )
        res.raise_for_status()
        assert set(res.json()) == {"token"}
        return res.json()["token"]


@asynccontextmanager
async def connect(base: str, token: str):
    async with (
        httpx.AsyncClient(
            timeout=60,
            trust_env=False,
            follow_redirects=False,
            headers={"Authorization": "Bearer " + token},
        ) as http,
        streamable_http_client(base + "/mcp", http_client=http) as (read, write, _),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


async def call(
    client: ClientSession,
    name: str,
    arguments: dict | None = None,
    reject: str | None = None,
) -> dict:
    result = await client.call_tool(name, arguments or {})
    data = result.structuredContent
    assert isinstance(data, dict), f"{name} omitted structuredContent"
    if reject:
        assert result.isError and data["error"]["code"] == reject, (
            f"{name} expected {reject}"
        )
    elif result.isError:
        raise AssertionError(f"{name} returned {data['error']['code']}")
    return data


def approval(preview: dict, stage: str = "ordinary") -> dict:
    return {
        "confirmation_id": preview["confirmation_id"],
        "stage": stage,
        "request_id": str(uuid4()),
    }


async def check(base: str, city: str = "Bengaluru") -> None:
    first = await issue(base, city)
    second = await issue(base, city)
    async with connect(base, first) as client, connect(base, second) as other:
        tools = (await client.list_tools()).tools
        names = {item.name for item in tools}
        assert (REQUIRED | EXTRA) <= names
        assert all(
            t.inputSchema["type"] == "object"
            and t.outputSchema
            and t.outputSchema["type"] == "object"
            and t.description
            for t in tools
        )
        print("Discovered", sorted(names), flush=True)
        page = await call(
            client,
            "search_restaurants",
            {"city": city, "max_total_paise": 50000, "limit": 3},
        )
        if not page["items"]:
            raise RuntimeError(
                "No open match. Use a served city during opening hours or run the controlled HTTP tests."
            )
        restaurant = page["items"][0]
        dish = restaurant["matching_dishes"][0]
        assert (
            dish["eligible"]
            and dish["veg_type"] == "veg"
            and "peanut" not in dish["allergens"]
        )
        menu = await call(client, "get_menu", {"restaurant_id": restaurant["id"]})
        assert any(x["id"] == dish["id"] and x["eligible"] for x in menu["items"])
        args = {
            "dish_id": dish["id"],
            "quantity": 1,
            "limits": {"max_total_paise": 50000},
        }
        added = await call(client, "add_to_cart", args)
        mine, theirs = await asyncio.gather(
            call(client, "view_cart"), call(other, "view_cart")
        )
        assert added == mine and mine["items"][0]["dish_id"] == dish["id"]
        assert theirs["items"] == [] and mine["cart_id"] != theirs["cart_id"]
        preview = await call(
            client, "preview_order", {"expected_version": mine["version"]}
        )
        assert not preview["requires_extra_approval"] and preview["cart"] == mine
        await call(
            client,
            "place_order",
            {**approval(preview), "confirmation_id": "invalid"},
            "CONFIRMATION_REQUIRED",
        )
        await call(other, "place_order", approval(preview), "CONFIRMATION_REQUIRED")
        # This automated approval is only for the simulator's fresh test account.
        placed = await call(client, "place_order", approval(preview))
        assert placed["state"] == "placed"
        key = {"order_id": placed["order"]["order_id"]}
        tracked = await call(client, "track_order", key)
        assert (
            tracked["events"][0]["status"] == "PLACED"
            and tracked["total_paise"] == mine["total_paise"]
        )
        await call(client, "place_order", approval(preview), "CONFIRMATION_USED")
        await call(other, "track_order", key, "ACCESS_DENIED")
        await call(other, "cancel_order", key, "ACCESS_DENIED")
        assert not (await call(client, "view_cart"))["items"]
        print(
            "PASS",
            restaurant["id"],
            dish["id"],
            tracked["total_paise"],
            "paise",
            tracked["status"],
            "replay and isolation verified",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--city", default="Bengaluru")
    opts = parser.parse_args()
    asyncio.run(check(opts.base_url.rstrip("/"), opts.city))
