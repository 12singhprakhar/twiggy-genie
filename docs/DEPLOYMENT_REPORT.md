# Deployment report

## Public production verification — 26 December 2026

**PASS.** The [Render frontend](https://twiggy-genie-x82s.onrender.com/) and its same-origin API were exercised from outside Render with HTTPS verification enabled. The authenticated Streamable HTTP URL is `https://twiggy-genie-x82s.onrender.com/mcp`. All checks used synthetic accounts and simulated orders. The observations below supersede the earlier deployment blockers.

### Reproducible check

From backend/ with the locked environment installed, the existing deployment script exited with code 0.

```sh
uv run --locked python -m scripts.check_deployment --base-url https://twiggy-genie-x82s.onrender.com --city Mumbai --allow-simulated-order
```

| Public check | Observed evidence |
|---|---|
| Routing | GET / returned HTTP 200 HTML. /login served the SPA. [Health](https://twiggy-genie-x82s.onrender.com/health) returned 200 ok and [readiness](https://twiggy-genie-x82s.onrender.com/ready) returned 200 ready. |
| Request boundaries | GET and POST /mcp without credentials returned 401. Nested POST /mcp/mcp returned 404. A foreign Origin on POST /api/chat returned 403. Redirects were disabled. |
| Identity | POST /api/eval/token returned only token. Repeated requests yielded distinct authenticated user IDs. A veg profile with peanuts and a 500 rupee budget came back with peanut and 50,000 paise. Missing and invalid REST credentials returned 401. A different account could not read the conversation (404). |
| SDK | Official Python client initialized on /mcp with bearer authentication. Discovery returned 12 tools with object input and output schemas. Fresh users had separate carts. |
| Simulated checkout | The SDK selected R068 and D1676 from the live Mumbai catalogue, checked menu eligibility, added one item, previewed and tracked a 23,100-paise order in PLACED state. Invalid and foreign confirmations were rejected. Replay failed and the other user could neither track nor cancel it. |
| Deterministic chat | “Suggest breakfast” returned text/event-stream with a successful restaurant search. First event at 1.002 s, completion at 3.293 s. |

### Supplemental live checks

* A separate Gemini 3.5 Flash-Lite request for vegetarian dosa without peanuts under 450 rupees streamed a first event at 0.481 s and completed at 5.151 s. Two model requests reported HTTP 200. The stream included tool activity, recommendations, a text delta and done. These are individual client observations, not latency percentiles or a proxy guarantee.
* A cart edit after preview caused CART_CHANGED and left order history empty. The owner then successfully removed an item, cleared the cart, added again, previewed, placed and cancelled a simulated order via MCP. The first supplemental probe had read total_paise at the wrong level and stopped before placement. The corrected probe used preview.cart.total_paise and passed on a fresh account.
* Vegetarian chicken, peanut-allergen and explicit budget conflicts returned DIET_VIOLATION, ALLERGEN_VIOLATION and BUDGET_EXCEEDED respectively. The cart remained empty.
* Headless Chrome exercised the deployed site with a synthetic signup, sign-out and login, profile editing, streamed tracking chat, catalogue search, quantity changes, review and rejection. Six portions triggered a second approval. There was no order link after the first approval. The second approval opened order tracking and cancellation succeeded. No page errors were observed. This browser check used the live site rather than the local Vite fixture.
* No critical application issue was found. This release only updates documentation. No credentials, raw traces, confirmation IDs or account identifiers are included.

Production verification covers the public interfaces. It did not include direct database access, an infrastructure restart, load testing, or a manual Inspector session. The SDK verified the protocol. Exact production row counts and restart behavior were not independently measured on Render. The earlier local evidence is retained below.

## Render startup incident — 26 December 2026

The owner reported a successful build and a pre-bind OperationalError with Render's internal PostgreSQL URL. The original catch in backend/app/serve.py hid the failing stage. The application requires verify-full, which the [internal Render endpoint does not support](https://render.com/docs/postgresql-creating-connecting). This is a confirmed configuration incompatibility. The original exception details and live Render account were unavailable. The subsequent public verification above confirmed the service was reachable.

The revised image failed before connection for a synthetic short Render internal hostname with reason render_internal_tls. With an untrusted self-signed PostgreSQL certificate on a test hostname, it reproduced OperationalError at connect with reason tls_verification_failed. No tables were written and test credentials were absent from captured output. With the test issuer explicitly trusted and hostname verification enabled, the same image completed revision 0005, served health and readiness, and passed local SSE and official MCP checkout checks. After restart, 120 restaurants, 3,000 dishes, four synthetic accounts and one simulated order persisted. The order progressed from PLACED to DELIVERED. No production database was modified. See [required configuration change](DEPLOYMENT.md#render-postgres-startup).

## Earlier release preparation

**Historical status before deployment.** GitHub returned public visibility and default branch main for [12singhprakhar/twiggy-genie](https://github.com/12singhprakhar/twiggy-genie). The repository and the hosted application have separate release steps. No public deployment or paid provisioning was performed.

## Local release evidence

* From backend/, `uv run --locked pytest -q --tb=short --show-capture=no -W error` passed 150 tests in 841.38 seconds using local PostgreSQL. After narrowing malformed URL exception handling, the production settings and health subset passed 14 tests in 36.57 seconds. These counts overlap. The container smoke used the image built before this error-handling cleanup. Rebuild from the reviewed source for the actual release.
* `uv run --locked ruff check .` passed and `uv run --locked ruff format --check .` found all 70 files formatted.
* The working-tree credential scan checked 62 tracked and 77 nonignored new files for three actual local secret values and common private key, JWT, database URI, cloud and GitHub token patterns. No matches were found. Git ignored .env. This was a current-file check, not a complete Git history audit.

The first build session ended during image export. After resuming, `docker build --progress plain --tag twiggy-eval:local .` completed. The root build used locked uv and npm dependencies, TypeScript, Vite, the catalogue and the Alembic chain. The web build emitted a large-chunk warning. The local Docker verification used a private temporary Docker network, a fresh PostgreSQL 17 container with an ephemeral TLS certificate and a local test host configuration. No production data was accessed. The temporary database, network and test web container were removed after testing.

| Check | Observed result |
|---|---|
| Port and TLS | Image served port 18317 under a PORT override. PostgreSQL reported an SSL connection with verify-full configured. |
| Initial startup | Alembic reached 0005. 120 restaurants and 3,000 dishes inserted, 0 rejected. Import warnings included 875 empty allergen lists and 8 nonstandard untrusted descriptions. |
| Health and boundaries | /health and /ready passed. /login returned the SPA. Missing bearer on /mcp returned 401. /mcp/mcp returned 404. Untrusted chat origin returned 403. |
| Chat streaming | In the production image, authenticated “Suggest breakfast” issued a successful search through the agent's own MCP client. First SSE event at 1.367 s, completion at 4.587 s. This deterministic request required no live Gemini inference. |
| SDK and simulation | Official client initialized on exact /mcp. Discovered 12 tools with typed schemas, including all eight mandatory names. Exercised search, menu, add, view, preview, invalid and foreign approvals, placement, tracking, replay, forbidden cross-user tracking and cancellation. The test did not invoke every optional tool. |
| Authorization | Separate evaluation tokens received distinct carts. The simulated order for R050 / D1228 totaled 13,600 paise and reached PLACED. Replay and foreign access were rejected. |
| Restart | The same database retained 120 restaurants, 3,000 dishes, four synthetic accounts and one order. The same bearer returned the same identity. The order advanced from PREPARING to DELIVERED with the test interval set to five seconds. |
| Repeat import | 120 unchanged restaurants and 3,000 unchanged dishes. Zero inserts, updates or rejections. |
