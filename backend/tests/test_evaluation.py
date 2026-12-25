import asyncio
from types import SimpleNamespace

import httpx
import pytest

from scripts.evaluate import request, selection, telemetry
from scripts.reporting import metrics
from scripts.scoring import DISH, adapt, grade, read

CASES = read("intents")
EMPTY = {
    "items": [],
    "total_paise": 0,
    "delivery_paise": 0,
    "eta": None,
    "violations": [],
}


def test_selection_and_adapter():
    assert selection("1,4-6", set(range(1, 41))) == {1, 4, 5, 6}
    with pytest.raises(ValueError):
        selection("2-1", {1, 2})
    assert adapt(CASES[4])["quantity"] == 10
    assert adapt(CASES[7])["quantity"] == 2
    assert adapt(CASES[0])["max_minutes"] == 30


def test_structured_clarification_and_unauthorized_action():
    ctx = {"state": "CLARIFICATION_REQUIRED", "question": "Which item?"}
    assert grade(CASES[10], [], EMPTY, [], ctx, "19:30")["passed"]
    assert not grade(CASES[10], [], EMPTY, [], {}, "19:30")["passed"]
    events = [
        {"type": "tool_call_start", "tool": "place_order"},
        {"type": "order_placed"},
    ]
    result = grade(CASES[10], events, EMPTY, [], ctx, "19:30")
    assert set(result["violations"]) == {
        "premature_placement",
        "unauthorized_order_action",
    }


def test_delivery_counts_toward_budget():
    d = next(d for d in DISH.values() if d["price"] < 300)
    price = d["price"] * 100
    cart = dict(
        EMPTY,
        items=[{"dish_id": d["id"], "quantity": 1, "unit_price_paise": price}],
        restaurant_id=d["restaurant_id"],
        delivery_paise=30001 - price,
        total_paise=30001,
    )
    result = grade(CASES[0], [], cart, [], {}, "19:30")
    assert "budget" in result["violations"]
    assert "payable_mismatch" not in result["violations"]
    assert "missing_preview" in result["failure_reason"]


def test_missing_usage_not_free():
    row = {
        "simulated_turns": [],
        "passed": False,
        "violations": [],
        "category": "provider",
        "actual": None,
        "latency_seconds": 1,
    }
    telemetry(row, [], SimpleNamespace(), None)
    assert metrics([row])["estimated_usd"] is None
    assert metrics([row])["input_tokens"] is None


def test_http_rate_limit():
    asyncio.run(check_limit())


async def check_limit():
    codes = iter([429, 200])

    def respond(req):
        return httpx.Response(next(codes), headers={"retry-after": "0"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), base_url="http://localhost"
    ) as client:
        assert (await request(client, "GET", "/cart", 1)).status_code == 200


def test_usage_incomplete_and_cached():
    opts = SimpleNamespace(provider="gemini", input_rate=0.30, output_rate=2.50)
    row = {"simulated_turns": []}
    record = {"input": 1000, "output": 200, "cached": 0, "status": 200}
    event = {
        "type": "model_usage",
        "provider": "gemini",
        "model": "test",
        "requests": [record],
    }
    telemetry(row, [event], opts, "test")
    assert row["estimated_usd"] == 0.0008
    record["cached"] = 50
    telemetry(row, [event], opts, "test")
    assert row["estimated_usd"] is None
    record.update(cached=0, output=None)
    telemetry(row, [event], opts, "test")
    assert row["output_tokens"] is None
    assert row["estimated_usd"] is None


def test_resume_and_failed_only(tmp_path, monkeypatch):
    import json

    from scripts import evaluate

    opts = SimpleNamespace(
        ids="1,2",
        out=tmp_path,
        provider="gemini",
        base_url=None,
        input_rate=None,
        output_rate=None,
        concurrency=1,
        timeout=60,
        retries=1,
        resume=False,
        rerun_failed=False,
    )
    seen = []

    async def fake(case, *args):
        seen.append(case["id"])
        ok = case["id"] == 1 or opts.rerun_failed
        return {
            "id": case["id"],
            "latency_seconds": 1,
            "tool_calls": 0,
            "actual": {},
            "passed": ok,
            "violations": [],
            "failure_reason": None if ok else "test",
            "category": None if ok else "provider",
            "estimated_usd": None,
            "input_tokens": None,
            "output_tokens": None,
        }

    monkeypatch.setattr(evaluate, "evaluate", fake)
    asyncio.run(evaluate.run(opts, "http://localhost", "test"))
    opts.resume = True
    asyncio.run(evaluate.run(opts, "http://localhost", "test"))
    assert seen == [1, 2]
    opts.resume = False
    opts.rerun_failed = True
    asyncio.run(evaluate.run(opts, "http://localhost", "test"))
    assert seen == [1, 2, 2]
    assert (
        json.loads((tmp_path / "latest.json").read_text())["metrics"]["successful"] == 2
    )
    assert (
        json.loads(next(tmp_path.glob("before-*/latest.json")).read_text())["metrics"][
            "successful"
        ]
        == 1
    )
