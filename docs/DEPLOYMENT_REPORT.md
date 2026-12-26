# Deployment report

## Render startup incident — 26 December 2026

The owner reported a successful build and a pre-bind OperationalError with Render's internal PostgreSQL URL. The original catch in backend/app/serve.py hid the failing stage. The application requires verify-full, which the [internal Render endpoint does not support](https://render.com/docs/postgresql-creating-connecting). This is a confirmed configuration incompatibility. The original exception details and live Render account were unavailable. A successful public deployment remains unverified.

The revised image failed before connection for a synthetic short Render internal hostname with reason render_internal_tls. With an untrusted self-signed PostgreSQL certificate on a test hostname, it reproduced OperationalError at connect with reason tls_verification_failed. No tables were written and test credentials were absent from captured output. With the test issuer explicitly trusted and hostname verification enabled, the same image completed revision 0005, served health and readiness, and passed local SSE and official MCP checkout checks. After restart, 120 restaurants, 3,000 dishes, four synthetic accounts and one simulated order persisted. The order progressed from PLACED to DELIVERED. No production database was modified. See [required configuration change](DEPLOYMENT.md#render-postgres-startup).

## Earlier release preparation

**Public release blocked.** GitHub returned public visibility and default branch main for [12singhprakhar/twiggy-genie](https://github.com/12singhprakhar/twiggy-genie). The repository and the hosted application have separate release steps. No public deployment or paid provisioning was performed.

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

The smoke command is documented in [DEPLOYMENT.md](DEPLOYMENT.md). The browser walkthrough there is still required on the public service. The Docker check verified the SPA response and APIs independently. It did not prove public browser interaction, provider edge buffering, cold-start latency or real account quotas.

## Deployment boundary

No authenticated Render CLI or connected Render integration was available. No managed database connection or verified service origin was supplied. The local development settings are not production secrets. Public frontend, backend and MCP URLs are therefore unavailable. Remote migration, seeding, authentication, model inference, browser checkout, SSE and MCP verification remain pending.

The owner must connect Render or use its dashboard, select an approved service plan, and configure the existing managed database, fresh JWT secret and Gemini key privately. Follow the [release gates and verification commands](DEPLOYMENT.md). Do not share credentials in chat. Only publish the final service links after verifying the actual origin.
