# Deploy Twiggy Genie on Render

Use one Docker web service and an existing managed PostgreSQL database. The repository-root Dockerfile builds React with npm ci and packages the static bundle, application, locked Python dependencies, Alembic migrations and four source catalogue files. It runs as UID 10001. The backend-only Dockerfile and compose.yaml remain local development tooling. Do not deploy Compose, Vite's development server or a separate MCP process.

## Release gates

1. Confirm the working tree and secret scan. The public [GitHub repository](https://github.com/12singhprakhar/twiggy-genie) must contain the intended release revision, including new files under backend/app, backend/migrations, frontend/src and the root Dockerfile. Publishing requires the owner's permission. Check the selected commit in Render before deploying.
2. In the existing PostgreSQL dashboard, select a dedicated Twiggy database. Confirm backup and restore access, a current snapshot, connection quota, and a role with table, foreign key, trigger, function and schema creation rights. Prefer a direct connection or session pool. Never use an unrelated production database. Review changed catalogue records before releasing.
3. In Render sign in, select the existing workspace and open the chosen Docker web service. If none exists, choose New > Web Service, connect the repository and select the approved branch. Review the available instance types, registry access, memory, runtime hours and costs first. Stop before provisioning if charges require approval. This runbook assumes no free allocation. Leave the root directory blank and set the Dockerfile path to ./Dockerfile and the context to the repository root. Leave Docker command empty. Use one instance, manual deployments, and /ready for the health check.
4. Enter the secrets below in Render Environment. Do not put them in Docker build arguments, Vite variables, Git, screenshots or support messages. Avoid importing the local .env. Render supplies the hostname and port. The only public listener binds to 0.0.0.0. See [Render web services](https://render.com/docs/web-services), [runtime variables](https://render.com/docs/environment-variables) and [health check host selection](https://render.com/docs/health-checks).
5. Deploy the approved revision. Check the seed counts and wait for readiness. Copy the exact HTTPS origin shown by Render into TWIGGY_BASE without a trailing slash. Run the checks below before distributing links. The frontend uses that origin, with no URL guessing or second frontend deployment.

## Render Postgres startup

1. In the existing Render Postgres database, open **Info → Connections** and copy the **External Database URL**. Keep the full DNS name and encoded credentials intact. The [Render Postgres connection guide](https://render.com/docs/postgresql-creating-connecting) documents that internal certificates are self-signed and do not support verify-full. Twiggy requires certificate chain and hostname verification. It rejects the short internal dpg-* hostname before connecting. Never infer an external hostname from a region or disable verification.
2. Check [outbound IP ranges](https://render.com/docs/outbound-ip-addresses) under the web service's **Connect → Outbound**. If external database access is restricted, allow those ranges on the database's Networking page, preserving other required rules. These ranges may be shared. Avoid opening the database to the entire internet.
3. In the web service's **Environment**, replace DATABASE_URL with the external URL as one secret value. Remove any Blueprint or environment group mapping that would restore the internal URL. Keep JWT_SECRET stable and GEMINI_API_KEY private. Do not override the Docker command or PORT. Save and deploy the reviewed main revision. There is no render.yaml in this repository. Deployment uses the root Dockerfile and dashboard settings.
4. Inspect the ordered startup JSON events. The last stage before failed identifies the failing operation. A port scan after a failed release is expected because Uvicorn binds only after commit. Do not start a second server, bypass release or reset the database.

| Last stage or reason | Follow-up |
|---|---|
| settings / render_internal_tls | Replace the short internal URL with the External Database URL. |
| settings / invalid_settings | Check the required settings below, including the JWT minimum length, HTTPS origins and bare hostname. |
| connect / tls_verification_failed | Check the full external DNS name, trust chain and CA bundle. Keep verify-full. |
| connect / authentication_failed or access_denied | Check the active database user, URL encoding and authorized web service IP ranges. |
| connect / dns_failed, connection_timeout, connection_refused, connection_limit, database_starting | Check DNS, network allowlist, database status and connection quota. Initial transient failures get three total attempts with one- and two-second delays. |
| release_lock, migrate, schema_check or seed | Check SQLSTATE, blocked sessions, migration head, schema ownership and permissions. The application checks all mapped tables before seeding. Missing catalogue files fail the image build. |
| commit | Inspect database health and persisted revision before retrying. The application never automatically repeats a release transaction after a write. |

Logs contain stage labels, exception class, a fixed diagnostic category and SQLSTATE when available. Share only these fields. Never send database URLs, raw driver errors or secrets. The Docker build checks the CA bundle, catalogue files and frontend entrypoint as the runtime user.

## Configuration

| Setting | Value or purpose |
|---|---|
| DATABASE_URL | Required secret. For Render Postgres use the External Database URL. Use a single DNS hostname and percent-encoded credentials. postgres, postgresql and postgresql+psycopg schemes all use psycopg 3. |
| JWT_SECRET | Required stable random secret, at least 32 characters. Generate privately with a password manager. Rotation invalidates sessions and pending approvals. JWT uses HS256 and fixed issuer and audience. |
| GEMINI_API_KEY | Required server-side Gemini generateContent key. Set billing and usage caps before exposing evaluation. |
| GEMINI_MODEL | Defaults to gemini-3.5-flash-lite. Confirm model access in the project. |
| APP_ENV, WEB_DIST | Image defaults production and /srv/web. Do not override with development values. |
| PORT, RENDER_EXTERNAL_HOSTNAME | Provider-supplied. The image defaults to port 10000. PUBLIC_HOST can select one verified custom domain instead. Use a bare lower-case hostname. Ensure Render probes it. |
| VITE_API_URL | Built as / by the production image. This resolves API calls to the actual serving origin. Never pass secrets to the frontend. |
| CORS_ORIGINS | Omit for same-origin service. If needed, use a JSON list of exact trusted HTTPS origins only. The primary domain is derived automatically. Development MCP_ALLOWED_HOSTS and MCP_ALLOWED_ORIGINS are replaced in production. |
| GENIE_MCP_URL | Leave unset. Internal loopback on the runtime PORT targets the same /mcp route. Only the local listener or the exact public HTTPS endpoint of this service is permitted. An internal connection avoids edge redirects and cold-start recursion. The external client always uses the public HTTPS origin plus /mcp. |
| GENIE_TIMEOUT, GENIE_MAX_CALLS | Default 60 seconds per turn and 12 tool calls. |
| ACCESS_TOKEN_MINUTES, EVAL_REQUESTS_PER_MINUTE | 30 minutes for JWT and evaluation identity, 120 evaluation requests per peer per minute. No separate evaluation secret. EVAL_MODEL and EVAL_COMPATIBLE_* only configure the optional evaluation runner. |
| CONFIRMATION_SECONDS, DELIVERY_PAISE | Defaults 300 and 0. Keep the second approval above INR 2,000. |
| SIMULATOR_ENABLED, TRANSITION_SECONDS | Image defaults true and 60 seconds per transition. |
| POOL_SIZE, POOL_OVERFLOW, DB_CONNECT_TIMEOUT | 5 persistent slots, 2 overflow, 10 seconds to connect. Keep space for other clients, migrations and overlapping releases. |
| LOG_LEVEL | INFO by default. DEBUG rejected in production. |

Production forces [PostgreSQL verify-full](https://www.postgresql.org/docs/current/libpq-ssl.html) using the image CA bundle, including on URLs with sslmode=require. If the provider uses a private CA, mount its public CA chain as a secret file and specify its absolute sslrootcert path in the connection URI. Do not disable verification. The provider must support psycopg, DDL, PostgreSQL triggers and advisory locks. Confirm quota and certificate requirements with the database owner.

## Release and recovery

The Docker command is `python -m app.serve`. Before binding, it takes a PostgreSQL transaction-scoped advisory lock, upgrades Alembic to head and seeds within the same transaction. The lock timeout is 30 seconds and statement timeout is 120 seconds for this release transaction. Failures roll back the release. Startup exits without printing connection URLs. Existing orders, accounts and cart tables are never reset. The importer may update existing catalogue rows and their allergen links by source ID. Do not run concurrent manual migrations.

For a supervised manual release with the environment already configured, run from /srv/backend in the production image. The first command performs the same atomic release without starting the server.

```sh
python -c "from app.config import Settings; from app.serve import release; release(Settings())"
alembic current
```

For separate maintenance steps when required, the following commit independently. Use one deployment operator and take a backup first.

```sh
alembic upgrade head
python -m app.seed
python -m app.seed
```

On an unchanged import, the second run must report zero inserts and updates. Compare the database counts and existing account and order counts before and after the release, accounting for live traffic.

```sql
SELECT version_num FROM alembic_version;
SELECT (SELECT count(*) FROM restaurants) AS restaurants,
       (SELECT count(*) FROM dishes) AS dishes,
       (SELECT count(*) FROM users) AS users,
       (SELECT count(*) FROM orders) AS orders;
```

The supplied catalogue has 120 restaurants and 3,000 dishes on a new database. Readiness checks revision 0005 and nonempty restaurant and dish tables. Update the expected revision alongside future migrations. For a failure, preserve logs without secrets, verify TLS and grants, and use a compatible prior image or a reviewed forward fix. Do not downgrade, truncate or delete the database automatically. Seed updates can change prices and availability. Review pending carts again.

## Verification

PowerShell from the repository root, after setting TWIGGY_BASE to the actual service origin. Keep this token private. The check script creates independent evaluation identities and authorizes one simulated order. Run only on a simulation.

```powershell
$base = $env:TWIGGY_BASE.TrimEnd('/')
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ready"
$body = '{"diet":"veg","allergens":["peanuts"],"city":"Mumbai","budget":500}'
$env:TWIGGY_MCP_TOKEN = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body).token
Set-Location backend
uv run --locked python -m scripts.check_deployment --base-url $base --city Mumbai --allow-simulated-order
Remove-Item Env:TWIGGY_MCP_TOKEN
```

Bash from backend/ after the token command in README.md

```sh
uv run --locked python -m scripts.check_deployment --base-url "$TWIGGY_BASE" --city Mumbai --allow-simulated-order
```

Use an open city, preferably 10:00–23:00 IST. The script verifies both health endpoints, frontend routing, unauthorized and nested MCP rejection, origin filtering, chat SSE and a tool result. It uses the official SDK on the exact /mcp path to initialize, discover typed tools, search, fetch a menu, add, preview, reject invalid and foreign approvals, place, track and reject replay and cross-user access. No redirect is followed. For Inspector choose Streamable HTTP and the full service URL ending in /mcp. Set Authorization to Bearer followed by one space and the evaluation token. Do not send the JWT in a query string.

In a fresh browser open the public HTTPS root. Sign up with a synthetic profile and sign in. Use Meal ideas to see the tool trace, then request a meal with Gemini. Confirm devtools shows text/event-stream events arriving before completion, with no proxy redirects. Add a compatible item, compare the cart line and payable total to the preview, approve a simulated purchase explicitly and follow its status through Orders. Reload the order route and compare after a controlled restart. Confirm another account cannot view it. Check for 403 origins, 429 backoff, 502/504 proxy errors and responses arriving all at once.

## Operating limits

* Cold starts include image loading, database connect, migration checks and catalogue validation. No remote latency or uptime guarantee has been measured. Keep the service awake during evaluation if the chosen plan supports that. Check real limits in the selected Render and database dashboards.
* A single process has at most seven pooled connections by default. A rolling overlap may double usage. Pool checkout timeout is three seconds. Connections are checked before reuse and recycled after five minutes. No database session is shared across MCP users.
* Per-process limits reset at restart. Forwarded client IPs are deliberately untrusted. A proxy may share a peer bucket among users. Add trusted edge throttling and model spend limits before broad use. Repeated evaluation identities persist after expiry. Monitor storage and set a retention policy separately.
* Chat sends comment heartbeats during long tool waits and disables caching and buffering where supported. An upstream proxy can still buffer or time out. The simulator stores status events and transition deadlines in PostgreSQL, then catches up overdue orders on restart. Live streams can disconnect. Re-read the cart, order and conversation before retrying any write. Never automatically replay approval.
* Monitor /health for process availability and /ready for database release state. Neither verifies Gemini billing, quota or response quality. Public checks must include a real model request before declaring the deployment ready.
