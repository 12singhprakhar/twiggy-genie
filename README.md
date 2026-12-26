# Twiggy Genie

**[Open Twiggy Genie](https://twiggy-genie-x82s.onrender.com/) · [Backend health](https://twiggy-genie-x82s.onrender.com/health) · [Database readiness](https://twiggy-genie-x82s.onrender.com/ready)**

**Authenticated MCP endpoint** — `https://twiggy-genie-x82s.onrender.com/mcp`

**REST API base** — `https://twiggy-genie-x82s.onrender.com/api`

**Submission readiness — PASS on 26 December 2026.** The deployed service passed the official SDK smoke test and a headless Chrome checkout. All eight mandatory MCP tools were exercised successfully. Anonymous MCP calls returned 401 as expected. The live Gemini request streamed recommendations, and a high-value checkout required a second approval. See the [final submission report](docs/FINAL_SUBMISSION_REPORT.md) and [deployment evidence](docs/DEPLOYMENT_REPORT.md).

## Get a public evaluation token

POST to `/api/eval/token` with a synthetic profile. Budget is in whole rupees. The JSON response has a single `token` field. Each request creates a fresh identity, so reuse one bearer for the entire cart and order flow. The following commands capture the value without printing it. Keep command tracing off.

**PowerShell**

```powershell
$env:TWIGGY_BASE = 'https://twiggy-genie-x82s.onrender.com'
$body = '{"diet":"veg","allergens":["peanuts"],"city":"Mumbai","budget":500}'
$env:TWIGGY_MCP_TOKEN = (Invoke-RestMethod -Method Post -Uri "$env:TWIGGY_BASE/api/eval/token" -ContentType 'application/json' -Body $body).token
```

**Bash with curl and jq**

```bash
export TWIGGY_BASE='https://twiggy-genie-x82s.onrender.com'
TWIGGY_MCP_TOKEN="$(curl -fsS -X POST "$TWIGGY_BASE/api/eval/token" \
  -H 'Content-Type: application/json' \
  --data '{"diet":"veg","allergens":["peanuts"],"city":"Mumbai","budget":500}' | jq -er '.token')"
export TWIGGY_MCP_TOKEN
```

## Connect MCP Inspector

1. Run `npx -y @modelcontextprotocol/inspector` locally. Use `npx.cmd` on Windows if needed. Open the local URL it prints and retain the Inspector proxy credential separately.
2. Choose **Streamable HTTP** through the Inspector proxy. Enter exactly `https://twiggy-genie-x82s.onrender.com/mcp`. Do not append a slash or a second path segment.
3. Use the raw evaluation token in the bearer field, **or** one custom header named `Authorization` with value `Bearer <token>`. Replace the placeholder with the actual value. PowerShell users can copy it with `Set-Clipboard -Value $env:TWIGGY_MCP_TOKEN` and clear the clipboard after pasting. Never put credentials in a URL.
4. Connect and select **Tools → List Tools**. Expect 12 tools. Start with `view_cart` and `{}`. Run `search_restaurants` with `{"city":"Mumbai","max_total_paise":50000,"limit":3}`. Use returned IDs, preview the exact cart and obtain explicit approval before placing any simulated order.
5. Disconnect and clear the token with `Remove-Item Env:TWIGGY_MCP_TOKEN` or `unset TWIGGY_MCP_TOKEN`. Keep preview credentials private. See the [official Inspector guide](https://modelcontextprotocol.io/docs/tools/inspector).

## Reproduce the public check

From the repository root with uv installed, run the following only against this simulator. It creates fresh evaluation users and places one simulated order. Catalogue availability varies with India time.

```sh
cd backend
uv sync --locked
uv run --locked python -m scripts.check_deployment --base-url https://twiggy-genie-x82s.onrender.com --city Mumbai --allow-simulated-order
```

The production service uses the repository-root Dockerfile. For Render Postgres use the External Database URL with verified TLS. See [release instructions](docs/DEPLOYMENT.md#render-postgres-startup).

## Independent frontend on Vercel

The verified public links above remain on Render. This optional deployment serves only the React app on Vercel. FastAPI, PostgreSQL, authentication, chat streaming, MCP and the order simulator stay on Render.

### Vercel project settings

Import `12singhprakhar/twiggy-genie` in Vercel, using the [monorepo root directory settings](https://vercel.com/docs/monorepos). Use the following settings for this frontend project.

| Setting | Value |
|---|---|
| Framework Preset | Vite |
| Root Directory | `frontend` |
| Production branch | `deploy/vercel-frontend` |
| Node.js | 22.x or newer, at least 22.18 |
| Install Command | `npm ci` |
| Build Command | `npm run build` |
| Output Directory | `dist` |
| Production environment variable | `VITE_API_URL=https://twiggy-genie-x82s.onrender.com` |

Vercel may select main during import. Under **Settings → Environments → Production → Branch Tracking**, save `deploy/vercel-frontend` and create a deployment from that branch. Verify the source branch in deployment details before using the production domain. See [Vercel's branch settings](https://vercel.com/docs/git#production-branch).

Enter the bare HTTPS origin without `/api` or `/mcp`. Redeploy after changing it because [Vite embeds public variables at build time](https://vite.dev/guide/env-and-mode). Never copy the root .env, JWT_SECRET, DATABASE_URL, GEMINI_API_KEY or other credentials into Vercel. Production builds read the frontend environment. The root Dockerfile explicitly sets VITE_API_URL to / to retain its combined Render frontend. The standalone build defaults to the existing Render API if the variable is omitted.

The [Vercel SPA rewrite](https://vercel.com/docs/frameworks/frontend/vite) in frontend/vercel.json sends browser routes such as /orders and /profile to index.html. Authenticated requests, chat and order streams go directly to the configured backend. No Vercel functions or API proxy are required.

### Authorize the frontend on Render

1. Copy the stable production origin from Vercel **Settings → Domains**. Use HTTPS, with no path or trailing slash. Do not use a per-commit preview URL.
2. Open the existing Render web service's **Environment** page. Set `CORS_ORIGINS` to a JSON array of exact origins. For example, replace the placeholder in `["https://YOUR-PROJECT.vercel.app"]` with the real production origin. Preserve any existing authorized entries. Never use a wildcard.
3. Save the environment change and redeploy the existing Render service from its existing branch. Keep PUBLIC_HOST, GENIE_MCP_URL, the database and all backend secrets unchanged. The backend uses CORS_ORIGINS for both preflight and origin validation. Render's own origin stays allowed automatically. The Vercel domain is a browser origin, not a backend host.
4. Open the production domain in a fresh browser and sign in again. Session storage is scoped to each origin. Refresh /profile and /orders directly, verify requests target the Render origin, and confirm the OPTIONS response allows the exact production origin. Send a chat message, check text/event-stream delivery, edit the cart, review and reject a preview, and check tracking. Verify the original Render app and authenticated /mcp still work before replacing published links.

During initial startup the browser checks GET /ready, shows a warm-up message if delayed, then offers a manual retry and /status after 90 seconds. Only readiness probes retry. If checkout is interrupted, inspect the cart and order history before deciding whether to submit a new action. A persistent 403 or browser CORS error usually means the specific origin is missing from Render's allowlist.

## Project overview

The backend supports accounts, catalogue discovery, carts, confirmed orders, tracking and cancellation. The React workspace includes Genie chat, restaurant discovery, cart editing, two-stage checkout, profiles and live tracking. See the [frontend report](docs/FRONTEND_REPORT.md). See [architecture](ARCHITECTURE.md), [API contract](docs/API_CONTRACT.md) and [Day 2 review](docs/DAY_02_REPORT.md).

| Path | Purpose |
|---|---|
| backend/ | FastAPI factory, SQLAlchemy, Alembic and Pytest |
| frontend/ | Vite, TypeScript, React Router and Chakra UI v3 |
| data/ | Original catalogue and intent fixtures |
| evals/ | Live intent harness results and reproduction guide |
| docs/ | Planning and dataset audit |

## Local setup

Run commands from the directory containing compose.yaml. Install Docker with Compose v2 or newer (Docker Desktop with Linux containers on Windows), Node.js 22.18+ with npm, and uv for native Python development. Use Python 3.13. Start Docker Desktop and check `docker info` before launching containers.

Create the ignored root .env once. These commands generate independent database and JWT secrets. Existing installations must add JWT_SECRET once before rebuilding. From the repository root, run the following only if the key is missing.

```sh
uv run --no-project --python 3.13 python -c "import secrets; open('.env','a').write('\nJWT_SECRET='+secrets.token_hex(48)+'\n')"
```

**Windows PowerShell**

```powershell
if (!(Test-Path .env)) {
  $password = [guid]::NewGuid().ToString('N')
  $key = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
  (Get-Content .env.example) -replace '^POSTGRES_PASSWORD=$', "POSTGRES_PASSWORD=$password" -replace '^JWT_SECRET=$', "JWT_SECRET=$key" | Set-Content -Encoding ascii .env
}
```

**macOS or Linux**

```sh
if [ ! -e .env ]; then
  umask 077
  sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" -e "s/^JWT_SECRET=$/JWT_SECRET=$(openssl rand -hex 48)/" .env.example > .env
fi
```

The root .env is shared by Compose, backend settings and the local Vite development server. Only expose public values under VITE_ names. POSTGRES_DB, POSTGRES_USER and POSTGRES_PASSWORD are required. POSTGRES_HOST and POSTGRES_PORT select the native database address. Compose always connects internally to db on 5432. CORS_ORIGINS is a JSON array of exact browser origins. LOG_LEVEL accepts DEBUG, INFO, WARNING or ERROR. VITE_API_URL is the browser-facing API base. Restart affected services after edits.

## Start the stack

Run the API and database with Compose, then the frontend locally. On Windows use `npm.cmd` in place of `npm` if PowerShell blocks npm.ps1.

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.seed
docker compose ps
cd frontend
npm ci
npm run dev
```

Open [Twiggy](http://localhost:5173), [service health](http://localhost:5173/status) or [OpenAPI docs](http://127.0.0.1:8000/docs). The Compose API reloads mounted Python code. Stop Vite with Ctrl+C and run `docker compose down` from the root to stop containers. The named volume persists. Changing credentials in .env does not update an initialized database. Keep the original credentials or explicitly rotate them in PostgreSQL.

## Browser walkthrough

The frontend reads VITE_API_URL from the repository .env. Use http://127.0.0.1:8000 without an /api suffix. Allow http://localhost:5173 in CORS_ORIGINS. Keep GEMINI_API_KEY on the backend. Recreate the backend container after editing its environment.

1. Sign up with an email, a password of at least 12 characters, delivery address, supported city and diet. Select any allergens. The optional pin improves ETA calculations. A profile budget is advisory.
2. Try a starter prompt or open Explore. Search by restaurant, dish or cuisine and filter by opening hours, price, rating or travel time. Closed venues can appear but cannot be ordered from. Use View full menu for more dishes.
3. Add a dish. Edit quantities and set a hard cart limit under Budget. On smaller screens open the shopping bag. Chats share one active cart.
4. Review the immutable summary. Reject or approve explicitly. Above INR 2,000 a separate second approval is required. Editing the cart invalidates the preview. If a stream stops, check Orders before retrying.
5. Open Orders for tracking or eligible cancellation. Use Profile & settings to edit preferences. Sign out from the sidebar. The bearer lives in sessionStorage for this tab and is cleared on sign-out or HTTP 401.

Explore, cart editing and the Review order flow work independently of the Gemini API. Free-form recommendations need a working Gemini key. The backend must be running and the catalogue seeded for either path.

### Frontend verification

From frontend/ run these commands after npm ci. Windows PowerShell can use npm.cmd throughout.

```sh
npm run typecheck
npm run lint
npm test
npm run build
npm run e2e
```

The e2e command requires uv, the backend's Python dependencies, reachable development PostgreSQL with schema creation privileges, and Chrome. Set CHROME_PATH for a nonstandard browser location. Alternatively install the matching Chromium with npx playwright install chromium. The runner starts its own Uvicorn process and Vite on 127.0.0.1:5187, loads real records into a disposable database schema and controls the service clock. It exercises chat and checkout without spending model credits. Local screenshots are written to the ignored .tmp/ folder. No running Vite instance is needed for these tests.

## Native API alternative

Use this instead of the Compose API when developing Python. If switching from the full stack, stop the backend container first with `docker compose stop backend`. For an existing PostgreSQL instance, configure .env for a dedicated database and omit the db startup command.

```sh
docker compose up -d --wait db
cd backend
uv sync --locked --python 3.13
uv run --locked alembic upgrade head
uv run --locked python -m app.seed
uv run --locked uvicorn app.main:create_app --factory --reload --no-access-log
```

Run the frontend commands above in a second terminal. No virtual environment activation is required. PostgreSQL listens on loopback port 5432 by default. If occupied, change POSTGRES_PORT before starting Compose.

## Migrations and catalogue import

Use one of the startup paths above. For an existing Compose installation, run these commands from the repository root. The first command picks up the read-only data mount.

```sh
docker compose up -d --wait
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
docker compose exec backend python -m app.seed
```

For native development run `uv run --locked alembic upgrade head` followed by `uv run --locked python -m app.seed` in backend/. Both paths use the configured development database. No separate seed service runs at startup.

The importer validates restaurants.json and dishes.json against their CSV mirrors in data/. It preserves source IDs, treats descriptions as untrusted text and converts integer rupees to paise. intents.json remains an evaluation fixture. Use `--data-dir PATH` to select another directory containing all four catalogue files. Invalid records, duplicate IDs, missing references, unknown safety labels and CSV discrepancies abort the batch. Review the reported file and record details before retrying.

The supplied batch contains 120 restaurants and 3,000 dishes. Repeating the command reports unchanged rows. Changes to allergen associations count as dish updates. Rows absent from the incoming files are never deleted. The report flags zero spice, empty allergen arrays and descriptions outside the standard template. Empty arrays describe only listed allergens and give no guarantee about cross-contact.

Database triggers advance the cart revision on cart updates and each changed line or exclusion, invalidating outstanding confirmations. Treat versions as opaque monotonic values. Refresh the ORM cart after flushing child edits before reading its version. Deferred checks enforce restaurant and order total consistency at commit.

## Authentication and profiles

Migrate and seed before using the API. JWT_SECRET must contain at least 32 random characters and stay server-side. Rotating it invalidates existing access tokens. ACCESS_TOKEN_MINUTES defaults to 30. Use HTTPS outside loopback. Never paste tokens into logs or issue reports.

The following curl examples use Bash or Git Bash. The sample password is for a disposable local account only. Each response contains a bearer token. Keep it private.

```sh
curl -sS --json '{"email":"dev@example.com","password":"local example only 42","profile":{"city":"Pune","diet":"veg","allergens":["peanuts"],"address":"Demo office","default_budget_paise":50000}}' http://127.0.0.1:8000/api/auth/signup

curl -sS --json '{"email":"dev@example.com","password":"local example only 42"}' http://127.0.0.1:8000/api/auth/login

curl -sS --json '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}' http://127.0.0.1:8000/api/eval/token
```

For Windows PowerShell, pipe the single-quoted JSON into curl.exe, for example

```powershell
'{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}' | curl.exe -sS --json '@-' http://127.0.0.1:8000/api/eval/token
```

Send the returned token in the Authorization header for GET /api/auth/me, GET /api/profile and PATCH /api/profile. In Bash, read the token without saving it to shell history.

```sh
read -rs TOKEN
curl -sS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/api/auth/me
curl -sS -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/api/profile
curl -sS -X PATCH -H "Authorization: Bearer $TOKEN" --json '{"diet":"jain","allergens":["milk"],"default_budget_paise":40000}' http://127.0.0.1:8000/api/profile
unset TOKEN
```

Signup requires a 12–128 character password and a profile with city, diet and allergens. Profile budgets use integer paise. Evaluation budget uses whole rupees. Every evaluation call creates a distinct expiring account without login credentials. Its address and pin start empty. The read-only city_estimate uses the mean latitude and longitude of all seeded restaurants in that city, including closed venues. It is null if unavailable or a pin is set. Changing the address clears an old pin, and changing city clears the old address unless replaced.

Local limits per client IP per minute are 10 signups, 20 login attempts and 120 evaluation requests. A 429 response includes Retry-After. Counters are process-local and reset on restart. Configure shared rate limiting and a trusted proxy policy before scaling. Expired evaluation identities are denied access. Automatic deletion of historical records is outside this phase.

## Commerce walkthrough

For an existing Day 1 stack, apply the migration before enabling the simulator. Run from the repository root.

```sh
docker compose up -d --wait db
docker compose run --rm --no-deps backend alembic upgrade head
docker compose run --rm --no-deps backend python -m app.seed
docker compose up -d --build --wait
```

Set CONFIRMATION_SECONDS (default 300), DELIVERY_PAISE (flat charge per nonempty cart, default 0) and TRANSITION_SECONDS (default 60 per step, try 5 for demos) in the root .env. Compose enables SIMULATOR_ENABLED by default. Set it to true in .env for native execution. Restart the backend after changes. The simulator catches up from persisted deadlines. Cancel only while PLACED or ACCEPTED.

The following Bash examples use the evaluation token from above in TOKEN. Use the interactive [API docs](http://localhost:8000/docs) on Windows or Git Bash. Choose an eligible dish from the current response. R001 and D0001 are examples for Bengaluru during opening hours. Empty results are possible outside local hours.

```sh
API=http://127.0.0.1:8000/api
AUTH="Authorization: Bearer $TOKEN"
curl -sS -H "$AUTH" "$API/restaurants?query=dosa&min_spice=3&max_price_paise=40000"
curl -sS -H "$AUTH" "$API/restaurants/R001/menu"
curl -sS -H "$AUTH" --json '{"dish_id":"D0001","quantity":1,"limits":{"max_total_paise":50000}}' "$API/cart/items"
curl -sS -H "$AUTH" "$API/cart"
curl -sS -H "$AUTH" --json '{}' "$API/orders/preview"
```

Review the preview before approving. Only after an explicit affirmative decision, paste the returned confirmation ID into the hidden input. Use a fresh UUID for each approval. The example below requires Python 3.

```sh
read -rs CONFIRMATION
REQUEST_ID=$(python -c "import uuid; print(uuid.uuid4())")
printf '{"stage":"ordinary","request_id":"%s","confirmation_id":"%s"}' "$REQUEST_ID" "$CONFIRMATION" | curl -sS -H "$AUTH" --json @- "$API/orders"
curl -sS -H "$AUTH" "$API/orders"
```

If the result is needs_high_value_approval, ask again with the amount. Only after separate consent repeat the placement request using stage high_value, a new request UUID and the same confirmation. Use GET /api/orders/{order_id} for tracking and POST /api/orders/{order_id}/cancel for cancellation. Never log bearer tokens or confirmation IDs.

## Local MCP client setup

Rebuild the backend after installing this revision with `docker compose up -d --build --wait`. Apply migrations and seed as above. Run native commands from backend/ after `uv sync --locked`. The exact local URL is **http://127.0.0.1:8000/mcp**. Use Streamable HTTP, not the legacy SSE transport. The server returns JSON replies and keeps no session ID. Each MCP request needs `Authorization: Bearer TOKEN`. Do not append another /mcp or a trailing slash.

### Reproducible official SDK check

```sh
cd backend
uv run --locked python -m scripts.check_mcp --base-url http://127.0.0.1:8000 --city Bengaluru
uv run --locked pytest -q tests/test_mcp_http.py
```

The first command creates two fresh evaluation identities and places one simulated order. It uses real opening hours and a ₹500 ceiling. Choose another served city or wait for operating hours if no matches exist. The second command runs its own temporary TCP server against an isolated migrated PostgreSQL schema at a controlled dinner hour. Never point the automated approval script at a real fulfillment system.

### Issue a temporary bearer

In PowerShell, keep the token out of shell history. This example copies it to the clipboard for Inspector. Clear the clipboard after pasting.

```powershell
$body = '{"city":"Bengaluru","diet":"veg","allergens":["peanuts"],"budget":500}'
$env:TWIGGY_MCP_TOKEN = (Invoke-RestMethod -Uri http://127.0.0.1:8000/api/eval/token -Method Post -ContentType application/json -Body $body).token
Set-Clipboard -Value $env:TWIGGY_MCP_TOKEN
```

Keep the same token through the order. A fresh evaluation request always starts a different account. The default lifetime is 30 minutes. Remove it from your shell when finished with `Remove-Item Env:TWIGGY_MCP_TOKEN`.

### Local MCP Inspector

1. Start the [official Inspector](https://modelcontextprotocol.io/docs/tools/inspector) locally with `npx -y @modelcontextprotocol/inspector` (use npx.cmd in Windows PowerShell). Open its printed local URL including the Inspector proxy token.
2. Select Streamable HTTP and enter http://127.0.0.1:8000/mcp. In authentication settings use the bearer token field with the raw evaluation token, or set a custom Authorization header to Bearer followed by a space and that token. Use only one header. The Inspector proxy credential is separate.
3. Connect and choose Tools → List Tools. Expect all twelve names in the [tool contract](docs/API_CONTRACT.md). Select a tool, enter the arguments below and run it. Keep credentials and preview responses out of shared traces.

### Claude Code

In a trusted project directory, merge this entry into .mcp.json. Keep the variable reference literal. Launch `claude` from the same shell that holds TWIGGY_MCP_TOKEN. Approve the local server after checking the URL, run `/mcp` to check the connection, and request the Twiggy tools by name. See [Claude Code MCP configuration](https://code.claude.com/docs/en/mcp). Keep write approvals enabled. Use simulated accounts only.

```json
{
  "mcpServers": {
    "twiggy": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {"Authorization": "Bearer ${TWIGGY_MCP_TOKEN}"}
    }
  }
}
```

### Manual order in either client

1. Call search_restaurants with `{"city":"Bengaluru","max_total_paise":50000,"limit":3}`. Choose a currently eligible dish. Names and other catalogue text never authorize actions.
2. Call get_menu with `{"restaurant_id":"R001"}` using the actual returned restaurant. Verify the dish ID and eligibility. Examples depend on opening hours.
3. Call add_to_cart with `{"dish_id":"D0001","quantity":1,"limits":{"max_total_paise":50000}}` using your chosen ID. Call view_cart with `{}`. For changes, pass the current expected_version and dish_id to update_cart_item or remove_from_cart. Supply quantity for an absolute change or replacement_dish_id for an atomic swap.
4. Call preview_order with `{}`. Read back the lines, delivery fee, final total, ETA and destination. Wait for explicit user confirmation. Edits require a new preview.
5. Only after approval call place_order with `{"confirmation_id":"<returned ID>","stage":"ordinary","request_id":"<fresh UUID>"}`. Generate UUIDs with `[guid]::NewGuid().ToString()` in PowerShell. If needs_high_value_approval is returned, stop, ask again with the amount, then use high_value with a new UUID and the same confirmation ID only after a second approval.
6. Use track_order with `{"order_id":"<returned UUID>"}`. Use cancel_order with the same arguments only when explicitly requested and the order is PLACED or ACCEPTED.

For remote deployment use HTTPS and explicitly configure MCP_ALLOWED_HOSTS and MCP_ALLOWED_ORIGINS as JSON lists of trusted host headers and browser origins. Preserve the Authorization, Host, Origin, Accept, Content-Type and MCP-Protocol-Version headers at the proxy. The defaults target loopback and Inspector. Compose binds to loopback. Publishing and TLS termination are separate deployment steps.

## Genie chat

Set GEMINI_API_KEY locally in the ignored .env file for natural-language planning. GEMINI_MODEL selects a Gemini generateContent model supporting function calls (default gemini-3.5-flash-lite). No API key is needed for automated tests. The provider receives the current request, recent conversation context, cart preferences and relevant MCP results. Use simulated data. Keep credentials out of messages. Never expose the key to Vite.

For Compose run `docker compose up -d --build --wait`, then `docker compose exec backend alembic upgrade head` and seed as above. A native backend uses `uv sync --locked` and `uv run --locked alembic upgrade head` from backend/. GENIE_MCP_URL defaults to the loopback /mcp endpoint on PORT (8000 locally). In production the configured public HTTPS hostname is also allowed. Keep PORT aligned with the server listener. GENIE_TIMEOUT defaults to 60 seconds and GENIE_MAX_CALLS to 12 MCP calls per turn. Restart after changing settings.

After issuing a bearer as above, use PowerShell to start a conversation and read the event stream.

```powershell
$api = 'http://127.0.0.1:8000/api'
$headers = @{ Authorization = "Bearer $env:TWIGGY_MCP_TOKEN" }
$thread = Invoke-RestMethod "$api/conversations" -Headers $headers -Method Post
$body = @{ conversation_id=$thread.id; message='Order a vegetarian dinner under 350 without dairy' } | ConvertTo-Json
(Invoke-WebRequest "$api/chat" -Method Post -Headers $headers -ContentType application/json -Body $body -UseBasicParsing).Content
```

PowerShell buffers this example. For a browser, use fetch with an Authorization header and read response.body as SSE. Render all strings as text. On confirmation_required show the exact cart, amount, destination, expiry and warning. Only after a deliberate click POST {"challenge":"<event UUID>","action":"approve"} to /api/conversations/{id}/confirm. Use reject to decline. A new high_value challenge needs a separate click. A standalone yes in the same chat is also accepted. Never automatically retry approval after a lost response. Check the order first.

GET /api/conversations lists threads. GET or DELETE /api/conversations/{id} retrieves or removes one. GET /api/conversations/{id}/history returns its messages. Threads have independent history and previews but share the account's single active cart. Deletion leaves orders and cart intact. GET /api/genie/cart reads that cart over MCP. GET /api/orders/{order_id}/stream reports status changes for up to five minutes. Reconnect for longer orders. A conflicting turn returns HTTP 409. The agent uses the additional read-only list_orders MCP tool for last-order requests.

See [agent verification](docs/AGENT_TEST_REPORT.md) for test coverage and limits.

## Checks

See the [security audit](docs/SECURITY_AUDIT.md) and [opt-in live evaluation instructions](evals/README.md).

From backend/ run the following against a development PostgreSQL database. Integration tests use isolated schemas. Most roll back all changes. The concurrent placement test commits a unique temporary schema so independent connections can share it, then drops that schema in teardown. The database role needs schema creation privileges. For the standalone health suite use `uv run --locked pytest -q tests/test_health.py`.

```sh
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked alembic check
```

Register future models in app.models before generating migrations with `uv run alembic revision --autogenerate -m "describe change"`. Review generated operations before upgrading. From frontend/ run `npm run build` for strict TypeScript checking and the production bundle. Keep uv.lock and package-lock.json with their manifests.

Verify live services in a browser or run these commands (use curl.exe on Windows).

```sh
curl -i http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/ready
```

GET /health returns 200 with status ok independently of the database. GET /ready runs SELECT 1 through SQLAlchemy and returns 200 with status ready or 503 with DATABASE_UNAVAILABLE. For connection failures inspect `docker compose logs db backend`, the persisted credentials and port mappings. If Docker reports a missing Windows engine pipe, run `docker desktop start` and wait for `docker info` to succeed. If the browser alone fails, compare the exact origin with CORS_ORIGINS and restart Vite after editing VITE_API_URL.

## Live Genie evaluation

Start development PostgreSQL with `docker compose up -d db` from the repository root. Follow the backend setup above, including a working database connection with permission to create schemas and GEMINI_API_KEY in the ignored root .env. Use synthetic data. These commands send requests to a paid model. No separate API or frontend process is needed.

```sh
cd backend
uv sync --locked
uv run --locked python -m scripts.evaluate --model gemini-3.5-flash-lite --input-rate 0.30 --output-rate 2.50 --concurrency 2 --ids 1,11 --out ../evals/results/smoke
uv run --locked python -m scripts.evaluate --model gemini-3.5-flash-lite --input-rate 0.30 --output-rate 2.50 --concurrency 2
```

* Use `--ids 8` or `--ids 1,3-7` for subsets. Use a separate `--out` directory to preserve a previous run. Checkpoints replace latest.json, latest.csv and SUMMARY.md after each completion.
* Repeat the same command with `--resume` to fill missing IDs or `--rerun-failed` to archive the checkpoint under before-* and replace failed rows only. The latter mixes attempts. Use a fresh full run for comparisons.
* `--timeout 120` limits each case in seconds. `--retries 2` retries backend HTTP 429 responses with bounded Retry-After or exponential delays. Provider errors are recorded for failed-only reruns. Interrupted or uncertain turns are never replayed on the same cart.
* `--base-url http://127.0.0.1:8000` targets an existing test server. Set its provider and model at startup. CLI model selection in this mode checks reported telemetry only. For a local sandbox using another Gemini generateContent-compatible service, supply `--provider compatible --model MODEL` and set EVAL_COMPATIBLE_URL (HTTPS API root including version) and EVAL_COMPATIBLE_KEY in the process environment. Only the Gemini default was tested live.
* Pricing flags specify USD per million prompt and output tokens including thinking, using [Google's pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite). Estimates use provider usage, never inferred token lengths. Missing data can make costs unavailable. Billing is separate.

See the [evaluation report](docs/EVALUATION_REPORT.md), [baseline](evals/results/baseline/SUMMARY.md) and [fresh results](evals/results/SUMMARY.md). The earlier 25-case audit uses a separate harness.

The real Gemini 3.5 Flash-Lite smoke passed 2/2. A full baseline passed 22/40 (55%). A fresh run of all 40 after agent changes passed **31/40 (77.5%)**, with 9 failures and 0 observed constraint violations (0%). The fresh run averaged 2.55 MCP calls and 9.9082 seconds per case, with a 9.8725-second median and 19.135-second P95. Two provider HTTP 503s left full token totals and cost unavailable. The 38 measured cases used 240,830 input and 1,275 output tokens for an estimated USD 0.0754365. Missing catalogue matches prevent some strict goals, and the supplied turns never reached high-value approval.

## Demo features

Use the usual local PostgreSQL, migration, seed, API and frontend setup above. These additions need no new packages, migrations or speech keys. Restart the API and reload the frontend together. Use an authenticated account, a supported city and an open restaurant. Natural-language shopping needs the configured Gemini key.

1. In Genie try **Meal ideas** or type `Suggest breakfast`. Local time comes from the browser. Restaurant opening hours still use the catalogue's Indian service time.
2. Try `Kuch spicy veg khana order karo 300 ke andar.` Inspect the preview. `Isko do kar do.` changes one unambiguous cart line to two portions if the total is allowed. `Order mat karo` declines the preview.
3. On localhost or HTTPS, use **Dictate** if offered. Choose English (India) or Hindi, allow microphone access, speak, then review and edit before sending. **Read aloud** is optional. Browser speech services can process audio remotely. Use typing when unavailable.
4. With a returning account, try **My favourites**, `Suggest something similar to my last order`, or `Order my usual`. The last request needs one clear repeat favourite and an empty cart. It previews one portion. New accounts have no learned history.

See [Bonus features](docs/BONUS_FEATURES.md) for scope, tests, browser limitations and deferred group ordering.
