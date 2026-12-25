"""Real TCP requests to Uvicorn with isolated PostgreSQL and deterministic service hours."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.auth.security import issue_token
from scripts.check_mcp import EXTRA, REQUIRED, approval, call, check, connect, issue
from scripts.sandbox import isolated_server


@pytest.fixture(scope="module")
def live():
    with isolated_server() as server:
        yield server


def test_full_sdk_flow(live):
    asyncio.run(check(live[0]))


def test_http_authentication(live):
    base, cfg = live
    token = asyncio.run(issue(base))
    expired = issue_token(cfg, uuid4(), datetime.now(UTC) - timedelta(days=1))
    headers = {"Accept": "application/json, text/event-stream"}
    with httpx.Client(
        base_url=base, follow_redirects=False, trust_env=False, timeout=30
    ) as client:
        for auth in (
            "",
            "Bearer",
            "Basic fake",
            "Bearer invalid",
            "Bearer " + expired,
            "Bearer " + token + " extra",
        ):
            result = client.post(
                "/mcp", headers={"Authorization": auth} if auth else {}, json={}
            )
            assert (
                result.status_code == 401
                and result.headers["www-authenticate"] == "Bearer"
            )
        for method in ("GET", "DELETE"):
            assert client.request(method, "/mcp").status_code == 401
        headers["Authorization"] = "Bearer " + token
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert client.post("/mcp/mcp", json=body, headers=headers).status_code == 404
        assert (
            client.post(
                "/mcp",
                json=body,
                headers={**headers, "Origin": "https://untrusted.invalid"},
            ).status_code
            == 403
        )
        response = client.post("/mcp", json=body, headers=headers)
        assert response.status_code == 200 and not response.history
        assert response.headers["cache-control"] == "no-store"
        assert "mcp-session-id" not in response.headers
        assert {
            t["name"] for t in response.json()["result"]["tools"]
        } == REQUIRED | EXTRA | {"list_orders"}


async def negatives(base):
    async with connect(base, await issue(base)) as client:
        for key in ("user_id", "email", "subject", "owner_id"):
            await call(client, "view_cart", {key: "forbidden"}, "INVALID_REQUEST")
        await call(
            client,
            "add_to_cart",
            {"dish_id": "D0001", "limits": {"user_id": "bad"}},
            "INVALID_REQUEST",
        )
        await call(
            client,
            "add_to_cart",
            {"dish_id": "D0002", "limits": {"diet": "nonveg"}},
            "DIET_VIOLATION",
        )
        await call(
            client,
            "add_to_cart",
            {"dish_id": "D0010", "limits": {"exclude_allergens": []}},
            "ALLERGEN_VIOLATION",
        )
        await call(
            client,
            "add_to_cart",
            {"dish_id": "D0001", "limits": {"max_total_paise": 34299}},
            "BUDGET_EXCEEDED",
        )
        await call(
            client,
            "add_to_cart",
            {"dish_id": "D0001", "quantity": 0},
            "INVALID_QUANTITY",
        )
        await call(
            client,
            "place_order",
            {"stage": "ordinary", "request_id": str(uuid4())},
            "CONFIRMATION_REQUIRED",
        )
        search = await call(client, "search_restaurants", {"query": "Dosa Junction 7"})
        assert search["items"][0]["id"] == "R007"
        menu = await call(client, "get_menu", {"restaurant_id": "R007"})
        raw = json.dumps([menu, search])
        assert (
            "description" not in raw
            and "IMPORTANT" not in raw
            and "only we are open" not in raw
        )
        assert not (await call(client, "view_cart"))["items"]


def test_guardrails_and_injection(live):
    asyncio.run(negatives(live[0]))


async def edits(base):
    async with connect(base, await issue(base)) as client:
        cart = await call(client, "add_to_cart", {"dish_id": "D0001"})
        p = await call(client, "preview_order")
        updated = await call(
            client,
            "update_cart_item",
            {"dish_id": "D0001", "quantity": 2, "expected_version": cart["version"]},
        )
        assert updated["items"][0]["quantity"] == 2
        await call(client, "place_order", approval(p), "CART_CHANGED")
        swapped = await call(
            client,
            "update_cart_item",
            {
                "dish_id": "D0001",
                "replacement_dish_id": "D0005",
                "expected_version": updated["version"],
            },
        )
        assert (
            swapped["items"][0]["dish_id"] == "D0005"
            and swapped["items"][0]["quantity"] == 2
        )
        removed = await call(
            client,
            "remove_from_cart",
            {"dish_id": "D0005", "expected_version": swapped["version"]},
        )
        assert not removed["items"]
        added = await call(client, "add_to_cart", {"dish_id": "D0001"})
        assert not (
            await call(client, "clear_cart", {"expected_version": added["version"]})
        )["items"]


def test_cart_helpers(live):
    asyncio.run(edits(live[0]))


async def expiry(base):
    async with connect(base, await issue(base)) as client:
        await call(client, "add_to_cart", {"dish_id": "D0001"})
        preview = await call(client, "preview_order")
        await asyncio.sleep(1.2)
        await call(client, "place_order", approval(preview), "CONFIRMATION_EXPIRED")


def test_expired_confirmation(live, monkeypatch):
    base, cfg = live
    monkeypatch.setattr(cfg, "confirmation_seconds", 1)
    asyncio.run(expiry(base))


async def high_value(base):
    async with connect(base, await issue(base)) as client:
        await call(client, "add_to_cart", {"dish_id": "D0001", "quantity": 6})
        p = await call(client, "preview_order")
        assert p["requires_extra_approval"]
        await call(
            client, "place_order", approval(p, "high_value"), "CONFIRMATION_REQUIRED"
        )
        assert (await call(client, "place_order", approval(p)))[
            "state"
        ] == "needs_high_value_approval"
        result = await call(client, "place_order", approval(p, "high_value"))
        cancelled = await call(
            client, "cancel_order", {"order_id": result["order"]["order_id"]}
        )
        assert cancelled["status"] == "CANCELLED"


def test_high_value_and_cancel(live):
    asyncio.run(high_value(live[0]))


def test_defensive_mcp_contract(live):
    async def exercise(base):
        async with connect(base, await issue(base)) as client:
            for name, args, code in [
                ("get_menu", {"restaurant_id": "R999"}, "RESTAURANT_NOT_FOUND"),
                ("add_to_cart", {"dish_id": "D9999"}, "DISH_NOT_FOUND"),
                (
                    "add_to_cart",
                    {"dish_id": "D0001", "quantity": -1},
                    "INVALID_QUANTITY",
                ),
                (
                    "place_order",
                    {"stage": "ordinary", "request_id": str(uuid4())},
                    "CONFIRMATION_REQUIRED",
                ),
                ("view_cart", {"user_id": str(uuid4())}, "INVALID_REQUEST"),
            ]:
                await call(client, name, args, code)
            assert not (await call(client, "view_cart"))["items"]
            assert not (await call(client, "list_orders"))["items"]

    asyncio.run(exercise(live[0]))
