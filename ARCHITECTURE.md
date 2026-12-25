# Twiggy Genie architecture

## Genie conversation and checkout

```mermaid
sequenceDiagram
    actor User
    participant Agent as Authenticated Genie SSE
    participant DB as PostgreSQL conversations
    participant Model as Gemini
    participant MCP as Twiggy MCP
    User->>Agent: Order vegetarian food under 500
    Agent->>DB: Claim owner and revision with expiring lease
    Agent->>MCP: Initialize, discover, read cart, tighten limits
    loop Bounded planning
        Agent->>Model: Allowed functions, user request and structured results
        Model-->>Agent: One proposed call
        Agent->>MCP: Validated search or edit with user bearer
        MCP-->>Agent: Eligible choices or versioned cart
    end
    Agent->>MCP: Preview current version
    Agent->>DB: Save encrypted approval and history
    Agent-->>User: Items, amount, destination, ETA and challenge
    User->>Agent: Make it two
    Agent->>DB: Consume prior pending state
    Agent->>Model: Resolve edit against cart
    Agent->>MCP: Update quantity and preview new version
    Agent->>DB: Save replacement approval
    Agent-->>User: Revised total and fresh challenge
    User->>Agent: Explicit approval
    Agent->>MCP: Recheck cart then submit ordinary stage
    opt High value
        Agent-->>User: Amount warning and distinct challenge
        User->>Agent: Separate explicit approval
        Agent->>MCP: Recheck and submit high_value stage
    end
    MCP-->>Agent: Order snapshot
    Agent->>DB: Save order reference and clear approval
    Agent-->>User: order_placed then done
```

An owner-scoped compare-and-set revision serializes a thread without holding database connections during model calls. The account cart remains shared. Every turn claims and clears the previous encrypted approval before external work. The encryption key derives from the JWT secret, owner and conversation. The UI challenge is independent of the MCP capability. Only application code can submit placement stages. The ordinary stage records the first high-value approval without creating an order. All commits and replay checks remain inside the existing MCP commerce boundary.

The adapter restricts model choices to discovery, cart, preview and a local response selector. Server templates render verified facts. Tool summaries contain names and status only. Chat and checkout use separate transactions. If a connection fails after placement, check order history before retrying. Persisted user messages and delivery summaries are personal data. Production deployments need retention and access policies.


## MCP transport and isolation

An exact Starlette Route delegates /mcp to the official Python SDK StreamableHTTPSessionManager. FastAPI enters a new manager's run context on startup and exits it before disposing the database engine. Stateless HTTP uses JSON replies. No resumable session, client-selected user ID, global principal or shared SQLAlchemy session is used. Each request must carry one valid bearer header. The transport checks the account before dispatch, including initialization and discovery. The SDK passes the individual HTTP request as context. Tool execution reauthenticates in a dedicated database session in a worker thread before invoking the shared service.

```mermaid
sequenceDiagram
    participant C as External MCP client
    participant A as Authentication
    participant T as MCP tool
    participant S as Commerce service
    participant G as Guardrail engine
    participant D as PostgreSQL
    C->>A: POST /mcp with bearer on every request
    A->>D: Verify subject exists and account is live
    alt Invalid authentication
        A-->>C: HTTP 401
    else Verified request
        A->>T: SDK initialize, tools/list or tools/call
        alt Protocol setup
            T-->>C: Negotiation or typed tool definitions
        else Commerce call
            T->>T: Validate strict schema and reject extra fields
            T->>S: Request principal and typed arguments
            S->>D: Load owner-scoped state and lock mutations
            S->>G: Evaluate applicable deterministic policies
            G-->>S: Decision or rejection code
            S->>D: Commit accepted changes or roll back
            S-->>T: Typed result or policy error
            T-->>C: structuredContent and isError
        end
    end
```

Each tool has an object input schema and an object output schema with success and error alternatives. Pydantic validates before dispatch so errors never echo invalid arguments. The SDK transports the result as structured JSON and equivalent text. A preview ID is intentionally returned to the caller and must be protected. The Genie orchestrator keeps it out of model prompts and traces. Approval requests attest to client actions. The server cannot verify human presence from a token.

## Implementation boundary

Accounts, catalogue, cart, checkout and order tracking run through FastAPI. REST and MCP reuse the same services. Genie uses a Gemini function-calling adapter. The policy module is app.guardrails.commerce. Restaurant and dish names are inert display values. No description enters the response schemas or authorizes an action.

Discovery intersects the profile, active cart and request filters. Restrictions form the ordered subsets Jain, vegetarian, eggetarian and unrestricted. Exclusions are unioned. Menus mark unsafe entries ineligible. A missing or unrecognized allergen declaration blocks the item. Explicit v1 empty arrays mean no listed allergens. Availability requires both the source flag and the daily Asia/Kolkata interval, inclusive start and exclusive end, including overnight windows.

Delivery uses a profile pin first, otherwise the arithmetic mean of all seeded locations in the profile city. The basis is returned. No estimate exists without either source. The [distance calculation](docs/DATA_ANALYSIS.md) uses a spherical radius of 6,371 km and rounds travel up to whole minutes at 20 km/h. Basket prep is the maximum prep time under parallel cooking. The catalogue supplies no delivery tariff. The configurable flat charge defaults to zero. A regular account needs a delivery address at preview. An evaluation account can use the city alone.

Migration 0004 adds orders.delivery_paise and owner-keyed cart_receipts. Deferred snapshot validation requires line totals plus delivery to equal the confirmed total. The migration refuses to downgrade if that would lose historical fees. Confirmation snapshots include destination, version, safety facts, line quantities and prices, charge, total and constraints. A 32-byte random secret is issued once and only its SHA-256 digest is stored. Owner row serialization protects cart creation and checkout races. Catalogue rows are read under shared locks. Preview, staged approval and placement are separate transactions. Final approval, consumption, purchase snapshots, first event and cart conversion share one commit.

The worker runs in the backend lifespan when enabled. Each batch takes at most 50 due rows with SKIP LOCKED and advances all missed steps from persisted deadlines. A restart can catch up without reissuing events. Cancellation competes for the same order lock and clears the deadline. Workers use database time. Demo timing is independent of delivery estimates.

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
| users | optional normalized email unique and Argon2id password_hash required together for regular accounts, kind regular/eval, optional eval expiry. No password login for eval |
| profiles | user_id PK and FK, city, optional address, paired optional lat/lng, diet, optional default_budget_paise ≥0, profile_version ≥0 |
| cart_receipts | (user_id,request_id) PK, command digest and original result for retry deduplication |
| restaurants | source id PK, name, city, cuisine, raw description, lat/lng double precision within ±90/180, rating numeric(2,1) 0–5, opens_at/closes_at local time parsed from open_hours, is_open, price_band 1–4 |
| dishes | source id PK, restaurant_id FK, name, veg_type veg/egg/nonveg, jain_friendly implies veg, spice_level 0–5, price_paise >0, prep_minutes >0, rating as above, derived allergen_state declared/unknown |
| allergens | canonical code text PK. Maintain versioned alias map in policy |
| user_allergens, dish_allergens, cart_allergens | owner FK (user_id, dish_id or cart_id respectively) and allergen_code FK, composite PK on both. Cart rows represent extra exclusions |
| carts | user_id FK, optional restaurant_id FK while empty, state active/converted/abandoned, version ≥0, optional active_cap_paise ≥0, optional stricter diet, optional max_eta_minutes >0, updated_at. Unique (id,user_id) for ownership references |
| cart_items | (cart_id,dish_id) PK, both FKs, quantity >0. Read current prices from dishes |
| confirmations | token_digest unique, (cart_id,user_id) FK to carts, cart_version, total_paise >0, immutable constraint_snapshot JSONB including profile version, policy version, destination, line IDs, quantities, prices, safety facts and ETA basis, expires_at after creation, optional invalidated_at and consumed_at mutually exclusive. Unique (id,user_id,cart_id) |
| approvals | (confirmation_id FK,stage) PK, stage ordinary/high_value, source, unique request_id, approved_at. Owner derived via confirmation |
| orders | user_id FK, restaurant_id FK, cart_id unique, confirmation_id unique, composite FK (confirmation_id,user_id,cart_id), delivery snapshot, delivery_paise ≥0, total_paise >0, eta_minutes, status, optional next_transition_at. One order per cart |
| order_items | (order_id,dish_id) PK and FKs, name_snapshot, unit_price_paise >0, quantity >0. Historical unit prices fixed |
| order_status_events | (order_id FK,sequence) PK, status, occurred_at, actor_kind. Unique (order_id,status) for this non-repeating state machine |

Normalize current data through foreign keys and joins. Freeze historical facts to preserve accepted terms. Restrict deletion of referenced catalogue/history records. Enforce single restaurant across all lines and matching order restaurant in the locked service transaction with deferred database constraint triggers for cross-table integrity. Verify nonempty orders and sum of line products plus delivery equals total at commit.

Index restaurants(city,cuisine,is_open,rating DESC,id), dishes(restaurant_id,veg_type,price_paise,id), reverse allergen joins (allergen_code,owner FK), cart_items(dish_id), confirmations(cart_id,cart_version), outstanding expiry, orders(user_id,created_at DESC), due orders(next_transition_at) where non-null. Unique partial index carts(user_id) where active. Event PK supports ordered history. At this scale filter text and compute distances within city before pagination. Review query plans before adding geospatial extensions.

## One deterministic policy

1. Derive subject from verified JWT. Scope every cart, approval, conversation and order lookup to that subject. Never trust model-supplied ownership, prices, open flags, address changes or safety verdicts.
2. Normalize case, whitespace, hyphens and plurals via explicit aliases (peanuts/groundnut → peanut, milk → dairy, eggs → egg, soya → soy, tree nuts → tree_nut). Keep peanut distinct from tree_nut. Ask about ambiguous “nuts” or exclude both. Unknown exclusions block selection pending clarification. Quarantine unknown dish labels or missing lists. For v1 only, use explicit arrays as declared, including empty arrays. Do not promise absence of traces.
3. Allowed sets are veg → veg, Jain → veg plus jain_friendly, eggetarian → veg or egg, nonveg → all three. Intersect with turn restrictions and union exclusions. Reject any allergen overlap. Neither consent nor budget approval bypasses this check.
4. Load canonical city, hours and current menu. Apply [availability and travel rules](docs/DATA_ANALYSIS.md). Filter recommendations before ranking. For explicit constraints use the same qualifying dish for all filters. Recheck the entire proposed basket on edits, preview and placement. Allow removal to recover from stale unsafe carts. Never authorize checkout while violations remain.
5. Total = sum(quantity × unit price) + delivery. The default profile budget is advisory. Intent 5 calls for separate high-value handling despite the ₹400 preference. Explicit cart spending limits are hard ceilings. “Under ₹300” becomes 29,999 paise, “at most ₹300” becomes 30,000. Missing differs from zero. Only authenticated settings may replace a hard limit. Model arguments can only tighten. Save user limits separately before an uncertain edit so a failed mutation cannot erase the user's instruction.
6. Omit descriptions from tool projections. Treat names as escaped data. Allowlist calls and validate parameters. Capture clear spending limits and exclusions from user input before allowing mutations. If parsing or reference resolution is uncertain, stop and ask. Never grant consent based on model output or retrieved content.

## Atomic operations

- Use short transactions under READ COMMITTED. Lock the user first. Placement also locks the owner-scoped confirmation, then the active cart. Lock restaurant and dish rows for shared reads in stable ID order. Catalogue writers take conflicting locks including parent dish for allergen edits. No remote calls under locks.
- Mutations check supplied version, build candidate lines in memory, validate and write once. Add increments an existing quantity. Set writes an absolute quantity. Replace removes source and inserts destination atomically, carrying quantity unless explicitly set. Reject absent source, identical target or existing destination pending clarification. Reject mixing restaurants. A sole-line replacement can switch restaurants with consent. Removing last line clears restaurant, retains constraints. Failed edits roll back. Every effective edit advances the opaque version (possibly more than once for multiple changed rows) and invalidates outstanding previews. Profile changes lock and invalidate affected carts too.
- Preview validates nonempty cart, invalidates prior preview, creates a random 256-bit opaque ID, stores only digest with configurable expiry (five minutes by default) and immutable binding. Return plaintext once to the caller. Check expiry using database wall time after lock waits. Ordinary approval and any additional high-value approval must apply to the same live preview.
- Placement locks and reloads ownership, version, lines, destination, restrictions, eligibility, hours, prices, total and approval state. Reject drift even at equal totals. Consume the locked live row under the database confirmation guard, insert order, items and PLACED event, schedule next transition and convert cart in one commit. Failure rolls everything back. Unique constraints stop concurrent duplicates. A replay cannot order again. Reconcile uncertain outcomes through order history.
- Worker claims due rows with FOR UPDATE SKIP LOCKED. Advance due edges in order, append each event and set the next due time atomically. Persist deadlines so restarts resume work. PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED. Cancellation from PLACED or ACCEPTED only → CANCELLED. Lock same order and recheck state. Terminal states have no deadline. Tracking reads durable history.
