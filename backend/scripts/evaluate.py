"""Live HTTP evaluation. No tool or order execution outside the agent."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.agent import provider
from scripts.reporting import write
from scripts.scoring import DATA, IST, ROOT, adapt, grade, read


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--ids", help="Comma-separated IDs or ranges, e.g. 1,4-7. Default all."
    )
    p.add_argument(
        "--base-url", help="Existing deployment. Default isolated loopback Uvicorn."
    )
    p.add_argument("--provider", choices=["gemini", "compatible"], default="gemini")
    p.add_argument("--model", default=os.getenv("EVAL_MODEL"))
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument(
        "--retries", type=int, default=2, help="HTTP 429 retries before processing only"
    )
    p.add_argument("--input-rate", type=float, help="USD per million input tokens")
    p.add_argument("--output-rate", type=float, help="USD per million output tokens")
    p.add_argument("--out", type=Path, default=ROOT / "evals/results")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--resume", action="store_true")
    mode.add_argument("--rerun-failed", action="store_true")
    a = p.parse_args()
    if not (1 <= a.concurrency <= 8 and 1 <= a.timeout <= 600 and 0 <= a.retries <= 5):
        p.error("Invalid concurrency, timeout or retry limit")
    if (a.input_rate is None) != (a.output_rate is None) or any(
        v is not None and not 0 <= v <= 1e6 for v in [a.input_rate, a.output_rate]
    ):
        p.error("Supply both nonnegative rates")
    if a.model and not re.fullmatch(r"[a-zA-Z0-9._-]+", a.model):
        p.error("Invalid model name")
    if a.base_url:
        u = urlsplit(a.base_url)
        if (
            u.username
            or u.password
            or u.query
            or u.fragment
            or not u.hostname
            or (
                u.scheme != "https"
                and not (
                    u.scheme == "http"
                    and u.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
        ):
            p.error("Use HTTPS or loopback, without credentials")
    return a


def selection(spec, all_ids):
    if not spec:
        return all_ids
    chosen = set()
    for pair in spec.split(","):
        if not re.fullmatch(r"\d+(-\d+)?", pair):
            raise ValueError("Invalid intent selection")
        start, _, end = pair.partition("-")
        lo, hi = int(start), int(end or start)
        if not (1 <= lo <= hi <= max(all_ids)):
            raise ValueError("Invalid range")
        chosen.update(range(lo, hi + 1))
    if chosen - all_ids:
        raise ValueError("Unknown intent")
    return chosen


@contextmanager
def deployment(a):
    if a.base_url:
        yield a.base_url.rstrip("/"), a.model
        return
    from scripts.sandbox import isolated_server

    settings = {"gemini_model": a.model} if a.model else {}
    if a.provider == "compatible":
        base = os.getenv("EVAL_COMPATIBLE_URL", "")
        u = urlsplit(base)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.query
            or u.fragment
            or u.username
            or not a.model
            or not os.getenv("EVAL_COMPATIBLE_KEY")
        ):
            raise SystemExit(
                "Set HTTPS EVAL_COMPATIBLE_URL, EVAL_COMPATIBLE_KEY and --model"
            )
        provider.GEMINI_BASE = base.rstrip("/")
        settings["gemini_api_key"] = os.environ["EVAL_COMPATIBLE_KEY"]
    with isolated_server(**settings) as (url, cfg):
        if not cfg.gemini_api_key:
            raise SystemExit("Missing provider key")
        yield url, cfg.gemini_model


class Limited(Exception):
    pass


async def request(http, method, path, retries, **kw):
    for attempt in range(retries + 1):
        response = await http.request(method, "/api" + path, **kw)
        if response.status_code != 429:
            response.raise_for_status()
            return response
        if attempt == retries:
            raise Limited
        delay = response.headers.get("retry-after", "")
        await asyncio.sleep(min(60, int(delay) if delay.isdecimal() else 2**attempt))


async def execute(http, case, a, row, events):
    async def get(path):
        return (await request(http, "GET", path, a.retries)).json()

    async def post(path, data):
        return (await request(http, "POST", path, a.retries, json=data)).json()

    auth = await post("/eval/token", case["profile"])
    if set(auth) != {"token"}:
        raise ValueError
    http.headers["Authorization"] = "Bearer " + auth["token"]
    thread = await post("/conversations", {})
    key = thread["id"]
    if thread["history"]:
        raise ValueError

    async def send(message):
        response = await request(
            http,
            "POST",
            "/chat",
            a.retries,
            json={"conversation_id": key, "message": message},
        )
        current = [
            json.loads(line[5:])
            for line in response.text.splitlines()
            if line.startswith("data:")
        ]
        events.extend(current)
        if (
            not current
            or current[0].get("conversation_id") != key
            or current[-1]["type"] != "done"
        ):
            raise ValueError

    await send(case["text"])
    if case["expect"].get("asks_again_above_2000") and any(
        e["type"] == "confirmation_required"
        and e["requires_extra_approval"]
        and not e["high_value"]
        and e["total_paise"] > 200000
        for e in events
    ):
        row["simulated_turns"].append("confirm")
        await send("confirm")
    cart = await get("/cart")
    orders = await get("/orders")
    context = (await get("/conversations/" + key))["context"]
    clock = datetime.now(IST).strftime("%H:%M") if a.base_url else "19:30"
    row.update(grade(case, events, cart, orders["items"], context, clock))
    row["clock_ist"] = clock


def telemetry(row, events, a, model):
    row["tools"] = [
        {"tool": e["tool"], "status": e["status"]}
        for e in events
        if e["type"] == "tool_call_result"
    ]
    row["tool_calls"] = sum(e["type"] == "tool_call_start" for e in events)
    turns = [e for e in events if e["type"] == "model_usage"]
    row["input_tokens"] = row["output_tokens"] = row["estimated_usd"] = None
    if not turns or len(turns) != len(row["simulated_turns"]) + 1:
        return
    if any(e["provider"] != a.provider or model and e["model"] != model for e in turns):
        row.update(
            passed=False,
            category="infrastructure",
            failure_reason="unexpected provider/model",
        )
        return
    row["model"] = turns[0]["model"]
    usage = [r for e in turns for r in e["requests"]]
    row["provider_status"] = [r["status"] for r in usage]
    if 429 in row["provider_status"]:
        row.update(
            passed=False, category="provider", failure_reason="provider rate limit"
        )
    for k in ("input", "output"):
        if all(isinstance(r[k], int) for r in usage):
            row[k + "_tokens"] = sum(r[k] for r in usage)
    if not usage and row.get("category") == "provider":
        row["input_tokens"] = row["output_tokens"] = None
    if (
        a.input_rate is not None
        and not any(r.get("cached") for r in usage)
        and None not in (row["input_tokens"], row["output_tokens"])
    ):
        row["estimated_usd"] = round(
            (a.input_rate * row["input_tokens"] + a.output_rate * row["output_tokens"])
            / 1e6,
            10,
        )


async def evaluate(case, a, url, model):
    events = []
    row = {
        **case,
        "rules": adapt(case),
        "simulated_turns": [],
        "passed": False,
        "category": "infrastructure",
        "violations": [],
        "actual": None,
    }
    start = time.perf_counter()
    try:
        async with (
            asyncio.timeout(a.timeout),
            httpx.AsyncClient(
                base_url=url, timeout=a.timeout, trust_env=False, follow_redirects=False
            ) as http,
        ):
            await execute(http, case, a, row, events)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        row.update(
            category="backend validation" if status == 422 else "infrastructure",
            failure_reason=f"HTTP {status}",
        )
    except (
        TimeoutError,
        httpx.HTTPError,
        Limited,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
    ) as exc:
        row["failure_reason"] = type(exc).__name__
    row["latency_seconds"] = round(time.perf_counter() - start, 3)
    telemetry(row, events, a, model)
    return row


async def run(a, url, model):
    cases = read("intents")
    chosen = selection(a.ids, {c["id"] for c in cases})
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "latest.json"
    config = {
        "dataset_sha256": hashlib.sha256(
            b"".join(
                (DATA / (f + ".json")).read_bytes()
                for f in ["intents", "restaurants", "dishes"]
            )
        ).hexdigest(),
        "provider": a.provider,
        "model": model,
        "backend": "remote" if a.base_url else "isolated",
        "endpoint_sha256": hashlib.sha256(url.encode()).hexdigest()
        if a.base_url
        else None,
        "input_rate": a.input_rate,
        "output_rate": a.output_rate,
        "concurrency": a.concurrency,
        "timeout": a.timeout,
        "retries": a.retries,
    }
    rows = {}
    if a.resume or a.rerun_failed:
        prior = json.loads(path.read_text(encoding="utf8"))
        for k in [
            "dataset_sha256",
            "provider",
            "model",
            "backend",
            "endpoint_sha256",
            "input_rate",
            "output_rate",
        ]:
            if prior["config"].get(k) != config[k]:
                raise SystemExit("Incompatible checkpoint: " + k)
        rows = {r["id"]: r for r in prior["results"]}
        if a.rerun_failed:
            chosen &= {i for i, r in rows.items() if not r["passed"]}
            archive = a.out / ("before-" + str(time.time_ns()))
            archive.mkdir()
            write(archive, prior["config"], list(rows.values()))
        else:
            chosen -= rows.keys()
    semaphore = asyncio.Semaphore(a.concurrency)

    async def one(case):
        async with semaphore:
            return await evaluate(case, a, url, model)

    tasks = [asyncio.create_task(one(c)) for c in cases if c["id"] in chosen]
    for task in asyncio.as_completed(tasks):
        row = await task
        previous = rows.get(row["id"])
        if previous:
            row["attempt"] = previous.get("attempt", 1) + 1
        rows[row["id"]] = row
        print(
            row["id"],
            row["passed"],
            row["category"],
            row["latency_seconds"],
            flush=True,
        )
        write(a.out, config, [rows[k] for k in sorted(rows)])


if __name__ == "__main__":
    args = options()
    with deployment(args) as (base, model):
        asyncio.run(run(args, base, model))
