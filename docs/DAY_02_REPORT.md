# Day 2 engineering report

24 December 2026 · Twiggy Genie

## Result

The authenticated commerce backend is ready for MCP adapter integration. Discovery, menu, cart, limits, preview, staged placement, tracking, history and cancellation run through shared Python services. The persistent worker runs in the Compose backend. The MCP server, conversational agent, chat UI and intent evaluation harness are still pending.

## Baseline and checks

The workspace contained Agent.md at the parent level and no AGENTS.md. Reviewed that file, the current project, architecture, docs, catalogue and intent fixtures. Git status was checked before implementation. The final working tree contains modified tracked files and new untracked commerce files. Docker Desktop was stopped on the initial attempt. Starting it restored access to PostgreSQL. Before new feature tests, the existing 58 tests passed in 84.32 seconds. Authentication and the eval token exchange remained in use.

- Migration 0004 adds delivery charges to historical orders and a per-owner request receipt table for cart retries. Existing line-sum validation now includes delivery. The downgrade refuses to discard nonzero historical charges.
- The first commerce run passed 28 tests and failed two. Fixed numeric restaurant matching (7 versus 97) and the error code for explicit null quantities.
- Final run of `uv run --locked pytest -q -W error --tb=short` passed **88 tests in 107.50 seconds** (58 existing and 30 commerce cases). Ruff lint and formatting checks passed for 42 Python files. Alembic reported 0004 at head with no pending schema changes. Compose validated and both containers reported healthy.
- The race regression uses two independent PostgreSQL sessions against a committed test schema. One placement succeeded, the other was rejected as consumed. The schema was removed in teardown. The lifecycle tests use controlled deadlines to exercise catch-up, terminal states and cancellation.
- Live Docker test with a fresh evaluation user searched Bengaluru, opened R001's menu and ordered D0011 for 34,300 paise. The city-based ETA was 52 minutes including 27 minutes of travel. Preview, placement, empty follow-up cart, history and tracking returned HTTP 200. The worker accepted the simulated order and authenticated cancellation produced PLACED → ACCEPTED → CANCELLED. This leaves one cancelled test order and an expiring evaluation identity in the development database.
- The dataset remains unchanged. The seed reported 120 restaurants and 3,000 dishes unchanged, zero rejected. It flagged 430 zero-spice rows, 875 empty allergen declarations and eight nonstandard descriptions. No model-based intent success, cost or latency measurements were made.

## Decisions and limitations

1. Discovery uses profile city and pin or a labelled centroid of seeded restaurant coordinates. An explicit city outside the delivery profile produces no deliverable results. Haversine distance at an assumed 20 km/h gives ceil(3 × km) minutes. Add the slowest line prep. No real road, queue or traffic data exists. Opening checks combine the source flag with daily local hours and handle overnight service.
2. Diet permissions intersect and allergen exclusions accumulate. Unknown safety declarations block selection. Empty arrays have the v1 meaning of no listed allergens and cannot establish absence of traces. Search never presents unsafe food as eligible. Direct menus can show flagged entries. Catalogue descriptions are absent from responses. Names are untrusted display text.
3. One active cart per owner, one restaurant per basket. Database triggers advance opaque revisions and revoke previews on changes. All money uses integer paise. The profile budget warns. Explicit caps apply to the whole basket including a configurable flat delivery fee (zero by default). Intent 5 motivates separating default preferences from approval above ₹2,000. It does not imply a particular Pune dish exists.
4. Account locks serialize edits. The latest preview binds the authenticated owner, cart, revision, profile, constraints, ETA, menu safety, prices and total. A random secret is returned once and only its digest persists. The default lifetime is five minutes. Above 200,000 paise the first approval creates no order. A second stage with a fresh UUID is mandatory. Server-side checks establish the request sequence. Future Genie code must independently establish separate affirmative user turns.
5. Only PLACED and ACCEPTED can be cancelled. Row locks, persisted deadlines and unique events protect worker transitions. Catch-up uses scheduled times. TRANSITION_SECONDS accelerates demos independently of the estimated delivery time. A real crash during a worker transaction was not injected.

## Files and usage

- backend/app/api/commerce.py, schemas/commerce.py and guardrails/commerce.py define the HTTP surface, data types and deterministic rules.
- backend/app/services/{discovery,cart,checkout,orders}.py and backend/app/simulator/worker.py implement the services and background loop.
- backend/app/{main,config,errors}.py, backend/app/models/__init__.py, backend/migrations/versions/0004_commerce.py, .env.example and compose.yaml provide configuration, persistence and integration.
- backend/tests/test_commerce.py adds regression coverage. The account fixture in backend/tests/test_accounts.py disables the worker to keep it away from the development database.
- [README](../README.md) includes startup, migration and curl examples. [API contract](API_CONTRACT.md) describes JSON fields and machine errors. [Architecture](../ARCHITECTURE.md) records persistence and locking decisions.

Example authenticated flow during local opening hours, using current results and separate user approval before the last step

1. GET /api/restaurants?query=dosa&max_price_paise=40000
2. GET /api/restaurants/R001/menu
3. POST /api/cart/items with `{"dish_id":"D0001","quantity":1,"limits":{"max_total_paise":50000}}`
4. POST /api/orders/preview with `{}`
5. POST /api/orders with `{"confirmation_id":"<preview secret>","stage":"ordinary","request_id":"<fresh UUID>"}`

## Next integration boundary

No local blocker remains for connecting the eight planned MCP tools. Verify the bearer on every request and use a new database session per operation. Use only tightening operations from model-selected tools. Treat previews as secrets and never grant approval from tool output. Before shared deployment, separate database runtime privileges from the local bootstrap account and replace process-local rate limiting. Run at least 25 supplied intents end to end only after implementing the agent and tools.
