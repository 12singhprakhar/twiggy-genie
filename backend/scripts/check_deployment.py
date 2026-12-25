"""Opt-in smoke check. Creates synthetic users and one simulated order."""

import argparse
import asyncio
import json
from time import monotonic
from urllib.parse import urlsplit

import httpx

from scripts.check_mcp import check, issue


async def verify(base: str, city: str) -> None:
    url = urlsplit(base)
    if (
        not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path
        or (
            url.scheme != "https"
            and not (
                url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
            )
        )
    ):
        raise ValueError("Use a bare HTTPS origin or local HTTP")
    async with httpx.AsyncClient(
        base_url=base, timeout=90, trust_env=False, follow_redirects=False
    ) as client:
        for path, expected in [("/health", "ok"), ("/ready", "ready")]:
            response = await client.get(path)
            response.raise_for_status()
            assert response.json()["status"] == expected
        assert "Twiggy" in (await client.get("/login")).text
        assert (await client.post("/mcp")).status_code == 401
        assert (await client.post("/mcp/mcp")).status_code == 404
        assert (
            await client.post(
                "/api/chat", headers={"Origin": "https://untrusted.invalid"}
            )
        ).status_code == 403
        print("Health, readiness, SPA, origin checks and MCP routing passed")
        client.headers["Authorization"] = "Bearer " + await issue(base, city)
        thread = await client.post("/api/conversations", json={})
        thread.raise_for_status()
        start = monotonic()
        events = []
        async with client.stream(
            "POST",
            "/api/chat",
            json={
                "conversation_id": thread.json()["id"],
                "message": "Suggest breakfast",
            },
        ) as stream:
            stream.raise_for_status()
            assert stream.headers["content-type"].startswith("text/event-stream")
            async for line in stream.aiter_lines():
                if not line.startswith("data:"):
                    continue
                events.append(json.loads(line[5:]))
                if len(events) == 1:
                    first = monotonic() - start
        assert events[0]["type"] == "message_start" and events[-1]["type"] == "done"
        assert not any(e["type"] == "error" for e in events)
        assert any(
            e.get("tool") == "search_restaurants" and e.get("status") == "ok"
            for e in events
        )
        print(
            f"Chat SSE first event {first:.3f}s, completion {monotonic() - start:.3f}s"
        )
    await check(base, city)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--city", default="Mumbai")
    parser.add_argument("--allow-simulated-order", action="store_true", required=True)
    args = parser.parse_args()
    asyncio.run(verify(args.base_url.rstrip("/"), args.city))
