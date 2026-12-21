# Day 1 engineering review

22 December 2026 · Twiggy Genie · Local development

**PASS for starting Day 2.** The verified baseline covers infrastructure, persistence, catalogue ingestion and account APIs. Production deployment and the complete assignment remain open. No unresolved critical or high finding was identified for this local scope.

## Scope and evidence

Reviewed the workspace engineering instructions in ../Agent.md (relative to the repository root, no AGENTS.md found), architecture, contracts, data analysis, implementation plan, application code, migrations, tests, dependency manifests, container configuration and setup documentation. Git reported an untracked project tree, so the review covers the current files without assuming a historical diff.

- FastAPI serves health, readiness, signup, login, authenticated identity, profile read/update and evaluation token issuance. The Vite/React frontend is a service status screen.
- PostgreSQL stores the 15 application tables. Composite ownership keys bind carts, confirmations and orders. The partial unique index allows one active cart per user. Prices and budgets use integer paise. The order schema includes item snapshots and event history. These models do not imply working order endpoints.
- Passwords use Argon2id with 64 MiB per operation, three iterations and parallelism two. Four password slots bound concurrent work per worker. Login uses a dummy verification for unknown accounts. Duplicate registration returns 409, revealing registration status.
- HS256 is fixed by the verifier. It checks issuer, audience, purpose, subject, issuance time, expiration and required token ID, then loads the unexpired account. Restricted response models and no-store headers protect credentials. The shared verifier is ready for a future MCP adapter.
- POST /api/eval/token requires diet, allergens and city. Optional budget is whole INR. Tests cover ₹500 → 50,000 paise, zero, omitted budget, rejection of invalid inputs, distinct identities and attempts to select another owner. Only token is returned. A read-only estimate averages all restaurant coordinates in the selected city when an evaluation user lacks a pin. No synthetic street address is stored.

## Findings by severity

| Severity | Finding and impact | Disposition |
|---|---|---|
| Critical | None identified in the reviewed scope | No critical issues open |
| High | Revision 0002 permitted edits to confirmation terms, reopening terminal confirmations and changes to accepted purchase details that preserved the line total. A lifetime check alone could accept a backdated consumption time. | Fixed in 0003. Database guards freeze bindings, reject terminal edits, check active cart ownership/version and wall-clock expiry, and protect purchase terms while permitting status and scheduling updates. The future placement service must still enforce approval and atomic creation. |
| High | The shared fixture hit PostgreSQL's five-second statement timeout during a large dish upsert. This blocked 28 tests and threatened reproducible startup. | Fixed by limiting each upsert page to 100 rows in the same transaction. No increase to the application timeout. Clean schema imports and repeat seeding passed. |
| Medium | Local Compose shares the bootstrap PostgreSQL superuser with the application. The role check confirmed superuser privileges. | Keep this installation private and loopback-bound. Before any shared deployment, split runtime and migration credentials, grant only required privileges and test denial of DDL to the API role. |
| Medium | Per-process IP limits reset on restart and can combine clients behind a proxy. Expired evaluation users remain stored. | Establish trusted client addressing, shared limits and a retention policy before external exposure. |
| Medium | No multi-connection tests for simultaneous edits, preview invalidation or concurrent consumption. No end-to-end evidence for the planned commerce flow. | Test transactions using independent connections when writing Day 2 services. Do not infer human approval from database constraints. |
| Low | The architecture proposes one version increment per logical edit. Triggers currently increment per changed line, exclusion or cart update. | Follow README guidance to refresh after flushing and compare opaque versions. Resolve the contract before exposing edits. |
| Low | The generated JS bundle is 509.91 kB minified and 144.37 kB gzip. Vite warns above 500 kB. | Measure again when adding screens. No build failure. |
| Low | Health and backend HTTP tests exist. No frontend test script, Playwright journey or configured backend static type checker was found. | Add browser coverage with the first user journey. TypeScript was checked during build. |

## Verification

| Check | Observed result |
|---|---|
| First full Pytest run | 22 passed, 28 setup errors in 142.52 seconds. The isolated signup rerun passed. The failing operation was fixture seeding. |
| Final backend suite with warnings as errors | **58 passed in 96.06 seconds** including eight new regression cases. Temporary schema upgrades and downgrade teardown completed. |
| Ruff lint and formatting | Passed, 32 files formatted consistently |
| Alembic | Development database upgraded from 0002 to 0003 head. No new upgrade operations detected. Trigger behavior is tested separately from metadata comparison. |
| Python dependency checks | uv lock --check and uv pip check passed |
| Frontend | npm ls succeeded. npm run build passed TypeScript and Vite. Offline npm audit reported zero findings with locally available data. No current online advisory clearance is implied. |
| Compose and live API | Compose configuration validated, backend and PostgreSQL healthy. GET /health, /ready and /openapi.json returned 200. OpenAPI confirmed the evaluation fields and token-only response. |
| Secret checks | Git ignores .env and the temporary database directory. Neither configured local secret was found by exact-value comparison across 62 repository and built JS files. This check does not cover arbitrary secrets, history or external logs. |

### Catalogue

On PostgreSQL 17.12, compared every normalized import field and source ID with stored rows and compared the full set of dish-allergen pairs. Zero differences. The importer also compares JSON with CSV. The fresh-schema tests asserted 120 restaurant inserts and 3,000 dish inserts. The final development seed produced the following counts.

| Entity | Stored | Inserted | Updated | Unchanged |
|---|---:|---:|---:|---:|
| Restaurants | 120 | 0 | 0 | 120 |
| Dishes | 3,000 | 0 | 0 | 3,000 |

Zero rejections. All 3,133 dish-allergen links matched. The 430 zero-spice rows, 875 explicit empty allergen lists and eight nonstandard descriptions were retained. Empty arrays carry no cross-contact guarantee. Unknown safety labels abort the batch. Both import and profile validation use the same explicit alias map. All descriptions remain untrusted irrespective of template matching. Distinct IDs with identical business fields were retained. The importer does not prune absent source records.

## Remaining mandatory work and Day 2 order

1. Implement deterministic availability, dietary compatibility, allergen exclusion, explicit budget limits and distance-based ETA. Test overnight hours, unavailable locations, alias handling and exact paise boundaries.
2. Build restaurant search and menu retrieval with combined filters and stable IDs. Keep catalogue descriptions outside instruction and authorization paths.
3. Add owner-scoped cart commands, absolute quantity changes and atomic replacements. Test concurrent updates, profile changes and rollback.
4. Build preview and placement with short-lived single-use confirmations, explicit consent, additional approval above ₹2,000 and final safety revalidation. Implement cancellation, tracking and restart-safe status simulation.
5. Subsequent mandatory milestones include all eight typed Streamable HTTP tools at /mcp, the Genie web conversation loop using those tools and the end-to-end evaluation harness. Run at least 25 supplied intents and measure success, violations, tool calls, latency and cost. **No intent evaluations were run in this review.**

Review changes are confined to the importer, migration 0003, catalogue regression tests and this report. No commerce route, MCP server or agent was added.
