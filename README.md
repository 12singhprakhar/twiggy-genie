# Twiggy Genie

Phase 3 adds authentication, user profiles and isolated evaluation accounts. See [architecture](ARCHITECTURE.md), [API contract](docs/API_CONTRACT.md) and [implementation sequence](docs/IMPLEMENTATION_PLAN.md).

| Path | Purpose |
|---|---|
| backend/ | FastAPI factory, SQLAlchemy, Alembic and Pytest |
| frontend/ | Vite, TypeScript, React Router and Chakra UI v3 |
| data/ | Original catalogue and intent fixtures |
| evals/ | Future evaluation harness |
| docs/ | Planning and dataset audit |

## Local setup

Run commands from the directory containing compose.yaml. Install Docker with Compose v2 or newer (Docker Desktop with Linux containers on Windows), Node.js 22.14+ with npm, and uv for native Python development. Use Python 3.13. Start Docker Desktop and check `docker info` before launching containers.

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

The root .env is shared by Compose, backend settings and Vite. Only expose public values under VITE_ names. POSTGRES_DB, POSTGRES_USER and POSTGRES_PASSWORD are required. POSTGRES_HOST and POSTGRES_PORT select the native database address. Compose always connects internally to db on 5432. CORS_ORIGINS is a JSON array of exact browser origins. LOG_LEVEL accepts DEBUG, INFO, WARNING or ERROR. VITE_API_URL is the browser-facing API base. Restart affected services after edits.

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

Open [the status screen](http://localhost:5173) and [OpenAPI docs](http://127.0.0.1:8000/docs). The screen checks API and database status on load and on demand. The Compose API reloads mounted Python code. Stop Vite with Ctrl+C and run `docker compose down` from the root to stop containers. The named volume persists. Changing credentials in .env does not update an initialized database. Keep the original credentials or explicitly rotate them in PostgreSQL.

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

## Checks

From backend/ run the following against a development PostgreSQL database. Integration tests create a unique schema inside a transaction, run migrations and import the original files, then roll back. The database role needs schema creation privileges. For the standalone health suite use `uv run --locked pytest -q tests/test_health.py`.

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
