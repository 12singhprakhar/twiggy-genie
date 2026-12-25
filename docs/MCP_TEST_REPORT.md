# MCP verification · 24 December 2026

## Result

The official Python MCP SDK 1.30.0 client initialized Streamable HTTP, discovered all eleven tools and completed a simulated order against a live Uvicorn process connected to development PostgreSQL. The native run used http://127.0.0.1:8001/mcp with the simulator worker disabled. The standard Compose endpoint is http://127.0.0.1:8000/mcp.

From backend/ with the database migrated and seeded, run

```sh
uv sync --locked
uv run --locked python -m scripts.check_mcp --base-url http://127.0.0.1:8000 --city Chennai
uv run --locked pytest tests/test_mcp_http.py -q -W error
uv run --locked pytest -q -W error
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked alembic check
```

Use port 8000 for Compose. Each live check creates two isolated evaluation users and persists one simulated order. The choice depends on local opening hours and compatible dishes. The native check selected R018 and D0446, totaled 34,100 paise and observed PLACED. Invalid and foreign confirmations were rejected. Reusing a consumed confirmation with a fresh request UUID failed. Concurrent cart reads stayed separate, the purchaser's cart emptied after checkout and the second user could neither track nor cancel that order.

The same live check passed on Compose at port 8000 with R018, D0446, 34,100 paise and PLACED. Both containers were healthy and /ready returned ready. The temporary native server was stopped. Together the two checks created four evaluation identities and two simulated orders.

Docker downloads stalled during the clean build. The running local image reuses the earlier backend image plus 13 Linux wheels verified against uv.lock. An offline installation from the locked production export with mandatory hashes passed uv pip check for all 43 packages. The normal clean Dockerfile build remains unverified. Retry from the repository root with `docker compose up -d --build --wait backend` when downloads work.

## Discovered schemas

The client reads inputSchema and outputSchema from tools/list. Each successful call returns structuredContent and equivalent JSON text. Tool failures set isError and return error with code, message and retryable. Protocol and HTTP authentication errors occur outside this envelope.

| Tool | Input | Success |
|---|---|---|
| search_restaurants | Optional city, cuisine, open_only and filters | Paged venues with eligible matches, prices and ETA |
| get_menu | restaurant_id and optional filters | Paged dishes with diet, allergens, spice, preparation, price and eligibility |
| add_to_cart | Default add requires dish_id, quantity defaults to one. Optional limits, expected_version and request_id. See API contract for other actions. | Versioned cart with lines, totals, limits and violations |
| view_cart | Empty object | Cart |
| preview_order | Optional expected_version | Validated cart, destination, ETA, confirmation_id, expiry and approval requirements |
| place_order | confirmation_id, stage and request_id UUID | Pending second approval or placed order |
| track_order | order_id UUID | Owner's order with history and ETA |
| cancel_order | order_id UUID | Updated order if eligible |
| update_cart_item | expected_version, dish_id and quantity or replacement_dish_id | Cart |
| remove_from_cart | expected_version and dish_id | Cart |
| clear_cart | expected_version | Cart |

All three supplementary edits accept an optional UUID request_id. Filters include query, diet, exclude_allergens, min_spice, min_rating, max_price_paise, max_total_paise, max_eta_minutes, cursor and limit. The total filter includes delivery on one unit. Persist a spending cap through cart limits. Evaluation budgets use whole rupees.

## Automated evidence

- Six TCP integration tests passed in 140.15 seconds using Uvicorn, real PostgreSQL schemas, imported records and a controlled dinner time.
- The full backend suite including those tests passed with warnings treated as errors, 94 passed in 119.93 seconds. Ruff lint and formatting passed. Alembic detected no pending schema changes.
- Exact /mcp initialization returned 200 without redirect or session ID. /mcp/mcp returned 404. Untrusted origin was denied. Missing, malformed, invalid and expired credentials were rejected. The client sent evaluation JWTs as Authorization bearer credentials on every request.
- Tests covered identity overrides, invalid quantities, diet and allergen conflicts, delivery-inclusive budget, injected catalogue text, stale and expired confirmations, versioned edits, high-value approval and cancellation. Catalogue descriptions are omitted from tool output.

## Scope

MCP Inspector and Claude Code procedures are in the README. Neither was run. Verification used the official Python client on loopback. Public HTTPS deployment remains unverified. The server enforces approval stages and ownership. A client must obtain actual human consent before submitting each approval. Automated approval in the check script is for simulated orders only.
