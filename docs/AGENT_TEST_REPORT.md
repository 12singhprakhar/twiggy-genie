# Genie agent verification · 24 December 2026

## Outcome

111 distinct backend tests passed across separate runs. The orchestration tests used a deterministic provider, a real Uvicorn listener, the official Python MCP SDK, isolated PostgreSQL schemas and supplied catalogue data. The Gemini adapter tests used HTTP mock responses. No Gemini key was available in the project environment or host, so live natural-language quality and model compatibility are unverified.

| Run from backend/ | Observed |
|---|---|
| uv run --locked pytest -W error -q --ignore=tests/test_genie.py | 94 existing tests passed in 549.11 s. The provider test file was added after collection. |
| uv run --locked pytest tests/test_genie.py -q -W error | 14 passed in 442.58 s |
| uv run --locked pytest -q tests/test_provider.py tests/test_genie.py::test_restrictions -W error | 4 passed in 27.89 s, including one repeated parser test |
| uv run --locked ruff check . | Passed |
| uv run --locked ruff format --check . | 56 files already formatted |
| uv run --locked alembic upgrade head followed by alembic check | Applied 0005 and detected no schema drift |

Reproduce all tests together with `uv run --locked pytest -W error -q`. PostgreSQL must be reachable with permission to create test schemas. The scripted provider never sends messages to Google.

## What was exercised

- A vegetarian order selected from a returned menu, preview without placement, trusted challenge approval, latest-order lookup, cancellation and terminal tracking stream.
- Jain discovery and preview, dietary violations, allergen traps, unsupported allergy pause, combined restrictions, impossible pricing, persistent budget and ETA, and ambiguous quantity clarification.
- Quantity changes, replacement, removal, stale UI challenge rejection, rejected previews, expired approvals, externally changed carts, high-value warning and distinct second approval.
- Injected catalogue descriptions omitted, model-requested placement blocked, identity override rejected, foreign thread retrieval, deletion and approval denied, independent same-owner thread unable to approve another preview.
- Provider outage, malformed arguments, function declaration conversion and header-only API key transmission. Only structured result summaries are streamed. The model never receives the server's placement capability.

The initial scripted checkout assumed a fixed ID on a rating-sorted menu page. Genie declined to use a dish absent from the observed options. The revised test selects an eligible returned ID. The full agent rerun passed.

## Live development check

Both Compose services were healthy after reload and /ready returned ready. On http://127.0.0.1:8000 a fresh evaluation bearer created a thread and sent a food request to POST /api/chat. The server emitted message_start, tool_call_start, tool_call_result, error with PROVIDER_UNAVAILABLE, text_delta and done. This verifies MCP connectivity and graceful handling of a missing key. The temporary conversation was deleted. The isolated evaluation account remains subject to expiry. No order was placed during that live check.

## Remaining validation

Configure GEMINI_API_KEY and GEMINI_MODEL as described in the README. The default follows [Google's model migration guidance](https://ai.google.dev/gemini-api/docs/deprecations). Recreate the backend to load environment changes. Use a fresh simulated account, inspect the actual selected menu and total, change the quantity and verify the new preview before approving. Recheck provider latency, model-specific schema acceptance and tool choices on the supplied sample intents.

The deterministic parser covers common English constraints and the model may supply additional restrictions. It cannot guarantee interpretation of every phrase. An unsupported explicit allergy pauses shopping in that thread. No catalogue label proves absence of cross-contact. The single account cart is shared across threads. Approved purchases can commit before a disconnect, so check latest order status before retrying. Browser rendering, proxy buffering, load tests and live model evaluation remain outside these results.
