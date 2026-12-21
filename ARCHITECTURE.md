# Twiggy Genie architecture proposal

Use one FastAPI modular monolith with a PostgreSQL database. Mount the official Python MCP SDK at exactly /mcp. Run the durable simulator from the same codebase under Docker Compose. React, Vite, TypeScript and Chakra UI provide the client. This is a design, with [data evidence](docs/DATA_ANALYSIS.md), [wire contracts](docs/API_CONTRACT.md) and [delivery plan](docs/IMPLEMENTATION_PLAN.md).

```mermaid
flowchart LR
  UI[React client] -->|JWT| REST[REST routes]
  UI -->|chat and SSE| Genie[Genie orchestrator]
  Genie <-->|structured suggestions| Model[Configurable model]
  Genie -->|same bearer tools| MCP[Streamable HTTP /mcp]
  External[External clients] --> MCP
  REST --> Boundary[Authentication and Pydantic validation]
  MCP --> Boundary
  Boundary --> Service[Commerce services]
  Service --> Policy[Deterministic policy and ETA]
  Service --> Repo[SQLAlchemy unit of work]
  Worker[Order simulator] --> Service
  Repo --> DB[(PostgreSQL)]
  Seed[Validated JSON seed] --> DB
```

Chat authenticates before opening the stream. Keep bearer credentials and confirmation secrets in server-controlled transport state, outside prompts, traces and logs. Genie uses an explicit bounded Python tool loop. Only MCP executes commerce for Genie. REST and MCP translate the same typed commands, policy decisions and errors. Keep auth, adapters, schemas, repositories, migrations, policy, orchestration and worker scheduling separate.

## Relational model

```mermaid
erDiagram
  USERS ||--o{ USER_ALLERGENS : excludes
  ALLERGENS ||--o{ USER_ALLERGENS : identifies
  ALLERGENS ||--o{ DISH_ALLERGENS : identifies
  DISHES ||--o{ DISH_ALLERGENS : declares
  RESTAURANTS ||--o{ DISHES : lists
  USERS ||--o{ CARTS : owns
  RESTAURANTS o|--o{ CARTS : supplies
  CARTS ||--o{ CART_ITEMS : contains
  DISHES ||--o{ CART_ITEMS : selects
  CARTS ||--o{ CART_ALLERGENS : excludes
  ALLERGENS ||--o{ CART_ALLERGENS : identifies
  CARTS ||--o{ CONFIRMATIONS : previews
  CONFIRMATIONS ||--o{ APPROVALS : records
  CONFIRMATIONS ||--o| ORDERS : authorizes
  USERS ||--o{ ORDERS : owns
  RESTAURANTS ||--o{ ORDERS : fulfills
  ORDERS ||--|{ ORDER_ITEMS : snapshots
  DISHES ||--o{ ORDER_ITEMS : references
  ORDERS ||--|{ ORDER_STATUS_EVENTS : records
```

### PostgreSQL dictionary

These are proposed storage fields. Source mapping is limited to [observed columns](docs/DATA_ANALYSIS.md). Use UUID primary keys id unless specified, text for source keys, timestamptz for instants, bigint integer paise for money, positive integer quantities, explicit enums or checked text for finite states. Required unless marked optional. Add created_at to operational records.

| Table | Columns and integrity |
|---|---|
| users | optional normalized email unique and Argon2id password_hash required together for regular accounts, kind regular/eval, city, optional address, paired optional lat/lng, diet, optional default_budget_paise ≥0, profile_version ≥0, optional eval expiry. No password login for eval |
| restaurants | source id PK, name, city, cuisine, raw description, lat/lng double precision within ±90/180, rating numeric(2,1) 0–5, opens_at/closes_at local time parsed from open_hours, is_open, price_band 1–4 |
| dishes | source id PK, restaurant_id FK, name, veg_type veg/egg/nonveg, jain_friendly implies veg, spice_level 0–5, price_paise >0, prep_minutes >0, rating as above, derived allergen_state declared/unknown |
| allergens | canonical code text PK. Maintain versioned alias map in policy |
| user_allergens, dish_allergens, cart_allergens | owner FK (user_id, dish_id or cart_id respectively) and allergen_code FK, composite PK on both. Cart rows represent extra exclusions |
| carts | user_id FK, optional restaurant_id FK while empty, state active/converted/abandoned, version ≥0, optional active_cap_paise ≥0, optional stricter diet, optional max_eta_minutes >0, updated_at. Unique (id,user_id) for ownership references |
| cart_items | (cart_id,dish_id) PK, both FKs, quantity >0. Read current prices from dishes |
| confirmations | token_digest unique, (cart_id,user_id) FK to carts, cart_version, total_paise >0, immutable constraint_snapshot JSONB including profile version, policy version, destination, line IDs, quantities, prices, safety facts and ETA basis, expires_at after creation, optional invalidated_at and consumed_at mutually exclusive. Unique (id,user_id,cart_id) |
| approvals | (confirmation_id FK,stage) PK, stage ordinary/high_value, source, unique request_id, approved_at. Owner derived via confirmation |
| orders | user_id FK, restaurant_id FK, cart_id unique, confirmation_id unique, composite FK (confirmation_id,user_id,cart_id), delivery snapshot, total_paise >0, eta_minutes, status, optional next_transition_at. One order per cart |
| order_items | (order_id,dish_id) PK and FKs, name_snapshot, unit_price_paise >0, quantity >0. Historical unit prices fixed |
| order_status_events | (order_id FK,sequence) PK, status, occurred_at, actor_kind. Unique (order_id,status) for this non-repeating state machine |

Normalize current data through foreign keys and joins. Freeze historical facts to preserve accepted terms. Restrict deletion of referenced catalogue/history records. Enforce single restaurant across all lines and matching order restaurant in the locked service transaction with deferred database constraint triggers for cross-table integrity. Verify nonempty orders and sum of line products equals total at commit.

Index restaurants(city,cuisine,is_open,rating DESC,id), dishes(restaurant_id,veg_type,price_paise,id), reverse allergen joins (allergen_code,owner FK), cart_items(dish_id), confirmations(cart_id,cart_version), outstanding expiry, orders(user_id,created_at DESC), due orders(next_transition_at) where non-null. Unique partial index carts(user_id) where active. Event PK supports ordered history. At this scale filter text and compute distances within city before pagination. Review query plans before adding geospatial extensions.

## One deterministic policy

1. Derive subject from verified JWT. Scope every cart, approval, conversation and order lookup to that subject. Never trust model-supplied ownership, prices, open flags, address changes or safety verdicts.
2. Normalize case, whitespace, hyphens and plurals via explicit aliases (peanuts/groundnut → peanut, milk → dairy, eggs → egg, soya → soy, tree nuts → tree_nut). Keep peanut distinct from tree_nut. Ask about ambiguous “nuts” or exclude both. Unknown exclusions block selection pending clarification. Quarantine unknown dish labels or missing lists. For v1 only, use explicit arrays as declared, including empty arrays. Do not promise absence of traces.
3. Allowed sets are veg → veg, Jain → veg plus jain_friendly, eggetarian → veg or egg, nonveg → all three. Intersect with turn restrictions and union exclusions. Reject any allergen overlap. Neither consent nor budget approval bypasses this check.
4. Load canonical city, hours and current menu. Apply [availability and travel rules](docs/DATA_ANALYSIS.md). Filter recommendations before ranking. For explicit constraints use the same qualifying dish for all filters. Recheck the entire proposed basket on edits, preview and placement. Allow removal to recover from stale unsafe carts. Never authorize checkout while violations remain.
5. Use exact checked arithmetic. Total = sum(quantity × unit price). Default budget acts as a ceiling until explicitly changed in profile. Persist a separate cart ceiling across turns. Effective cap is the smaller present value. “Under ₹300” becomes 29,999 paise, “at most ₹300” becomes 30,000. Missing differs from zero. A higher cart cap or removal requires a direct authenticated user decision. Model arguments can only tighten. Display any conflict and ask one question. Persist tightened constraints even when the requested item fails by saving constraints as a separate successful edit before attempting the item.
6. Omit descriptions from tool projections. Treat names as escaped data. Allowlist calls and validate parameters. Capture clear spending limits and exclusions from user input before allowing mutations. If parsing or reference resolution is uncertain, stop and ask. Never grant consent based on model output or retrieved content.

## Atomic operations

- Use short transactions under READ COMMITTED. Lock user then active cart, then affected restaurant and dishes in stable ID order (shared locks for catalogue reads that must remain current), then confirmation. Catalogue writers take conflicting locks including parent dish for allergen edits. No remote calls under locks.
- Mutations check supplied version, build candidate lines in memory, validate and write once. Add increments an existing quantity. Set writes an absolute quantity. Replace removes source and inserts destination atomically, carrying quantity unless explicitly set. Reject absent source, identical target or existing destination pending clarification. Reject mixing restaurants. A sole-line replacement can switch restaurants with consent. Removing last line clears restaurant, retains constraints. Failed edits roll back. Every effective edit increments version once and invalidates outstanding previews. Profile changes lock and invalidate affected carts too.
- Preview validates nonempty cart, invalidates prior preview, creates a random 256-bit opaque ID, stores only digest with five-minute expiry and immutable binding. Return plaintext once to the caller. Check expiry using database wall time after lock waits. Ordinary approval and any additional high-value approval must apply to the same live preview.
- Placement locks and reloads ownership, version, lines, destination, restrictions, eligibility, hours, prices, total and approval state. Reject drift even at equal totals. Consume with conditional update requiring one live unused row, insert order, items and PLACED event, schedule next transition and convert cart in one commit. Failure rolls everything back. Unique constraints stop concurrent duplicates. A replay cannot order again. Reconcile uncertain outcomes through order history.
- Worker claims due rows with FOR UPDATE SKIP LOCKED. Advance one legal edge per transaction, append event and set next due time atomically. Persist deadlines so restarts resume work. PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED. Proposed cancellation from PLACED or ACCEPTED only → CANCELLED. Lock same order and recheck state. Terminal states have no deadline. Tracking reads durable history.
