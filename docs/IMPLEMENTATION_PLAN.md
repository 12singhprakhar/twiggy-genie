# Implementation plan

Planning only. The [audit](DATA_ANALYSIS.md) establishes the baseline. The [architecture](../ARCHITECTURE.md) and [contracts](API_CONTRACT.md) are proposed decisions. No application or evaluation results exist yet.

## Recommended sequence

| Order | Work | Exit check |
|---|---|---|
|1|Freeze mandatory wire fixtures. Scaffold FastAPI modules, Docker Compose, PostgreSQL, SQLAlchemy 2.x, Alembic, configuration and secret-free .env.example|Migrate an empty database and exercise constraints against real PostgreSQL|
|2|Validate JSON in staging, compare CSV, parse hours, normalize money and allergens, upsert restaurants then dishes and reconcile joins by stable ID in one transaction|Two imports yield identical 120/3,000 records. Report file, row, ID and reason for errors. Abort invalid batches without partial writes. Preserve zero spice and duplicate-looking IDs|
|3|Implement Argon2id login, JWT verification, profile isolation and exact evaluation issuance|Identical token requests produce distinct subjects. Verify both against /mcp as soon as mounted. Reject identity injection|
|4|Build pure diet, allergen, budget, availability and ETA decisions with injectable time. Implement discovery and menu read models|Check fixture matches, closed flags, overnight boundaries, same-dish filters and city approximation|
|5|Implement locked basket edits, active limits, preview, staged approval, order snapshots and durable simulator|Race edits, replay, profile changes, price drift, cancellation and worker restart on separate connections|
|6|Expose REST and official SDK MCP adapters over these services|Compare outcomes from equivalent initial state across transports. Inspect all eight schemas and bearer handling with a remote client|
|7|Add explicit Genie loop, authenticated conversation state, React/Vite/TypeScript/Chakra UI, preview controls and SSE|Playwright verifies clarification, editing, refusal, two distinct approvals, and tracking. Trace proves Genie uses MCP only|
|8|Run end-to-end evaluation and fix regressions before optional work|Execute at least 25 supplied IDs, target all 40. Publish real measurements, failure reasons and limitations|

## Assignment risks and decisions to verify

| Unspecified or conflicting point | Proposed handling and regression case |
|---|---|
| No evaluator argument schemas beyond token example | Preserve exact names, path and token-only response. Test minimal R001 and D0001 inputs. Confirm external expectations for stage, request_id, pagination and money units before freezing |
| Static is_open versus local schedules | Always block false. Enforce both live. Test 01:59, 02:00, 10:00, 18:00 and 23:00 IST. Confirm whether grader assumes flag-only. Use a documented fixed clock for reproducible test runs only |
| No address in eval or ETA formula beyond prep plus travel | Permit simulated city-only checkout for eval. Confirm fallback, speed and parallel preparation. Test zero distance, missing pin, changed address and exact ETA cutoff |
| Empty list versus unknown, dietary hierarchy | Confirm v1 empty-list interpretation and eggetarian permission. Test null, unrecognized aliases, egg-bearing meat, Jain plus gluten and profile versus turn conflict |
| “Under” versus max_total, budget defaults and #5 | Enforce strict language, inclusive numeric maximum and harder of active limits. Test zero, exact cap and cumulative totals. Never infer an override from group size |
| No fee or serving model, no specified cart mixing or cancellation cutoff | Sum line prices only. Confirm single restaurant, quantity interpretation and cancellation through ACCEPTED. Test duplicate names, missing target, removal and failed replacement rollback |
| Catalogue gaps in #5, #6, #15 and #29 | Report no match and ask one focused question. Exercise actual injection IDs independently and high-value checkout with feasible supplied dishes. Never award success solely because a fixture is impossible |
| Human approval across external MCP clients | Confirm proposed two-stage placement shape. Test ₹2,000 versus ₹2,000.01, premature second stage, repeated turn, stale preview, forged catalogue approval and cross-user replay |
| Idempotency and concurrency | Simulate timeout after commit, two concurrent previews, two simultaneous placements, edit during approval, failed event insertion and worker/cancel contention. Require one durable outcome and no partial writes |

## Evaluation protocol

Use Pytest for policy tables, import parity, integration, schema and concurrency checks. Use Playwright for browser journeys. For each intent start a fresh principal and empty conversation, pass the supplied text unchanged and record profile, fixture ID, clock, model version, policy version and dataset revision. Compare every supplied expect key to observed actions and final state, including transient unsafe additions. Independently check all explicit constraints, even when absent from expect.

Keep first-turn clarification, safe refusal and completed checkout distinct. Script any follow-up approvals separately and label them synthetic. Record blocked or ambiguous fixtures with reasons and include them in reporting. Never infer approval from a test expectation. Add separate scenarios for eggetarian, replacement, tracking, cancellation and adversarial content without counting them toward the supplied minimum.

Report successes / attempted, violating cases and individual violations by category, total MCP calls / attempted including failures, wall-clock latency per case and median/p95, and actual provider cost from usage and recorded applicable rates. Mark unavailable cost unknown. Retain redacted traces and database assertions. Run lint, type checks, migration checks and the full regression suite before release. Defer voice, Hinglish and group features until mandatory behavior is stable.
