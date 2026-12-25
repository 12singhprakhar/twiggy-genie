# REST and MCP contracts

## Authenticated Genie endpoints

Use the same bearer as MCP. POST /api/conversations with no body creates a thread (201). GET /api/conversations lists owned threads with id, created_at and a title derived from the first message. GET /api/conversations/{id} returns history and context, including a pending UI preview if present. GET /api/conversations/{id}/history returns messages. DELETE /api/conversations/{id} returns 204. Foreign thread IDs return 404. Concurrent turns and stale challenges return 409.

POST /api/chat accepts conversation_id and message (1 to 1500 characters). POST /api/conversations/{id}/confirm accepts challenge (UUID) and action (approve or reject). Both stream text/event-stream. Event names match the type in each JSON data object. See backend/app/agent/events.py for exact payloads. A normal stream starts with message_start, includes tool_call_start and tool_call_result with safe status summaries, may include recommendations, cart_updated, order_status_updated, order_placed, error, text_delta and confirmation_required, then ends in done. Only a subsequent user action can approve. The UI challenge changes at each stage. Never send MCP confirmation IDs to the chat client.

The recommendations event contains restaurants (Match objects with matching_dishes) and dishes (eligible DishView objects from menus without restaurant metadata). Cards use matching IDs and prices returned by MCP. Chat history retains text. Clients should render catalogue strings as plain text.

GET /api/genie/cart returns Cart over MCP. GET /api/orders/{order_id}/stream emits changed order snapshots and heartbeat comments for up to five minutes. Terminal orders end the stream. The supplementary MCP list_orders tool takes optional cursor and limit and returns Page<Order> newest first for the verified owner.

## Current wire behavior

Account, commerce and Genie routes are implemented. Streamable HTTP is available at /mcp. The FastAPI schema at /openapi.json describes REST. Use tools/list for MCP inputSchema and outputSchema. Send Authorization: Bearer followed by the access token for every call. Never send a user ID.

MCP returns object-shaped structuredContent matching the REST success shape or {error:{code,message,retryable}} with isError=true. A text block repeats the same JSON. Inputs reject extra fields. The SDK handles initialization and JSON-RPC protocol errors. Authentication failures are HTTP 401. The endpoint is stateless and never depends on a session cookie or MCP session ID.

Three additional MCP editing tools use the same versioned cart service. All require expected_version and accept an optional request_id UUID. update_cart_item takes dish_id and either an absolute quantity or replacement_dish_id with optional quantity. remove_from_cart takes dish_id. clear_cart takes no other fields. Each returns Cart. add_to_cart retains the entire existing Edit union. The search and menu filters also accept max_total_paise for one matching unit including delivery. Persist hard cart constraints separately using limits. No tool accepts a budget replacement or profile mutation.

- GET /api/restaurants returns matching_dishes per restaurant. Numeric query terms match whole tokens. Case-insensitive query words must all occur in the combined restaurant name, cuisine and one dish name. A different city from the profile has no deliverable matches. Results default to available restaurants. Set open_only=false for inspection of closed venues, whose dishes remain ineligible. GET /api/restaurants/{restaurant_id}/menu returns eligible and flagged items by default. Use repeated exclude_allergens query parameters. Cuisine is an exact case-insensitive restaurant filter. Rating applies to the returned entity. Pagination uses nonnegative integer offsets in cursor and next_cursor, with limit 1–100. The end cursor is null.
- Profile pins override the labelled city_estimate fallback. ETA uses maximum prep plus ceil(3 × Haversine km). No travel estimate means ETA-constrained searches fail closed. Order placement requires a usable destination. All catalogue strings are untrusted. Description fields are omitted.
- GET /api/cart returns an active cart with restaurant, profile_diet, profile_allergens, default_budget_paise, limits, effective_cap_paise, warnings, violations, eta and line items. Carts and orders expose subtotal_paise, delivery_paise and total_paise. The default is a preference with DEFAULT_BUDGET_EXCEEDED warnings. Explicit max_total_paise includes delivery and is enforced even at zero.
- POST /api/cart/items also accepts optional limits to tighten the pending edit. Failed edits roll back. Persist constraints first through tighten_limits when they must survive failure. POST /api/cart/limits with mode replace is reserved for explicit owner changes to budget and ETA. Omitted spending and ETA fields clear those overrides in replace mode. Diet and exclusions can only tighten. A cart with violations allows removal, clearing and constraint changes. Preview blocks until all violations are resolved.
- POST /api/orders/preview accepts {} or expected_version. Each preview supersedes earlier ones. POST /api/orders requires the stage and a unique request_id UUID plus the opaque confirmation_id. Never infer consent from a token. A successful order closes the cart and the next GET creates an empty one. Order history is newest first. Cancellation is idempotent for CANCELLED, allowed in PLACED or ACCEPTED and rejected later. The worker emits one event per missed step as it catches up.
- A foreign or missing order returns 404 ACCESS_DENIED. Invalid or foreign confirmation IDs return CONFIRMATION_REQUIRED. Expired, consumed and superseded IDs return CONFIRMATION_EXPIRED, CONFIRMATION_USED and CART_CHANGED respectively. Other conflicts include REQUEST_CONFLICT, MIXED_RESTAURANT, ALLERGEN_UNKNOWN, ALLERGEN_VIOLATION, DIET_VIOLATION, RESTAURANT_CLOSED, BUDGET_EXCEEDED, ETA_EXCEEDED and LOCATION_REQUIRED. Invalid quantities return 422 INVALID_QUANTITY.

Only the evaluation exchange, /mcp transport, authentication requirements and mandatory tool names are fixed here by the assignment. Other names and behaviors below are proposals. Publish Pydantic input and output models as OpenAPI and MCP JSON Schema, including discriminated results. Reject extra fields and coercion of strings, floats or booleans to integers.

## Mandatory evaluation exchange

POST /api/eval/token with application/json

```json
{
  "diet": "veg",
  "allergens": ["peanuts"],
  "city": "CITY_FROM_DATASET",
  "budget": 500
}
```

HTTP 200

```json
{
  "token": "..."
}
```

Substitute a dataset city for the placeholder. budget is whole INR, so 500 becomes 50000 paise. Accept missing budget for fixtures without one. Require diet, allergens and city. Normalize aliases including peanuts. Each valid request creates a new isolated eval user even for identical bodies, with no user selector, email, address, prior login or additional header required. Never reuse an identity. Return only token. Accept it directly as Authorization: Bearer <token> on /mcp. Use short-lived signed JWTs with unique subject per account, expiry, issuer and audience checks. Rate-limit bursts with enough headroom for evaluation, expire temporary accounts and redact tokens. Never cache issuance.

## Types

Notation uses ? for optional input or absent output, [] for arrays, | for alternatives. All ordinary money fields are integer paise. IDs are strings retaining source padding, operational IDs UUID except opaque confirmation_id. Times use RFC 3339 offsets.

- Diet = veg | jain | eggetarian | nonveg. City = one of the six canonical cities. Pin = {lat:number,lng:number} in geographic range.
- Profile = {city:City,diet:Diet,allergens:string[],address?:string,pin?:Pin,default_budget_paise?:int≥0}. Only authenticated profile edits may change defaults. Null clears optional values on PATCH.
- Limits = {max_total_paise?:int≥0,max_eta_minutes?:int>0,diet?:Diet,exclude_allergens?:string[]}. Tighten by intersection. Discovery filters alone do not persist. Save user constraints before shopping.
- Filters = {query?:string,diet?:Diet,max_price_paise?:int≥0,min_rating?:number 0..5,max_eta_minutes?:int>0,min_spice?:int 0..5,exclude_allergens?:string[],cursor?:int,limit?:int 1..100}. Default limit 25. Rating refers to returned entity. Price is per unit. All bounds inclusive.
- ETA = {minutes:int,travel_minutes:int,basis:pin|city_estimate}. Restaurant = {id:string,name:string,city:City,cuisine:string,rating:number,price_band:int,open_hours:string,is_open:bool,available_now:bool,eta?:ETA,from_price_paise?:int}. is_open is the source flag.
- Dish = {id:string,restaurant_id:string,name:string,veg_type:veg|egg|nonveg,jain_friendly:bool,allergens:string[],spice_level:int,price_paise:int,prep_minutes:int,rating:number,eta?:ETA,eligible:bool,reasons:string[]}.
- Page<T> = {items:T[],next_cursor?:int}. Line = {dish_id:string,name:string,quantity:int>0,unit_price_paise:int,line_total_paise:int}.
- Cart = {cart_id:UUID,version:int,restaurant_id?:string,items:Line[],total_paise:int,limits:Limits,effective_cap_paise?:int,violations:string[]}.
- Preview = {cart:Cart,confirmation_id:string,expires_at:timestamp,eta:ETA,destination:string,requires_extra_approval:bool}. Destination shows city-only approximation for eval.
- Order = {order_id:UUID,restaurant_id:string,items:Line[],total_paise:int,eta:ETA,status:Status,events:{status:Status,occurred_at:timestamp}[]}. Status uses the six states in [architecture](../ARCHITECTURE.md).

## REST surface

All paths below are under /api. Signup and login are public alongside evaluation issuance. Verify bearer on all other operations. No owner ID parameters.

| Method and path | Request | Success |
|---|---|---|
| POST /auth/signup | {email:string,password:string,profile:Profile} | 201 {token:string} |
| POST /auth/login | {email:string,password:string} | 200 {token:string} |
| GET /auth/me | bearer token | {id:UUID,email:string or null,kind:regular or eval} |
| GET /profile, PATCH /profile | bearer token, partial Profile for PATCH | Profile plus read-only city_estimate:Pin or null |
| GET /orders | cursor?, limit? | Page<Order> newest first |
| POST /chat | {conversation_id:UUID,message:string} | authenticated SSE with conversation ID, text deltas, redacted tool summaries, preview, approval prompts, errors and done |
| POST /cart/limits | {expected_version:int,limits:Limits,mode:tighten or replace} | Cart. Replace only via explicit user settings action |

The following table maps the implemented REST routes to the eight mandatory tools. GET arguments use path/query, POST uses JSON with path IDs omitted from body. Default success 200. Return structured tool content with the same fields as REST.

| MCP name | REST equivalent | Typed tool arguments | Success |
|---|---|---|---|
| search_restaurants | GET /restaurants | Filters plus {city?:City,cuisine?:string,open_only?:bool} | Page<Restaurant> |
| get_menu | GET /restaurants/{restaurant_id}/menu | {restaurant_id:string} plus Filters | Page<Dish> |
| add_to_cart | POST /cart/items | Edit below | Cart |
| view_cart | GET /cart | {} | Cart |
| preview_order | POST /orders/preview | {expected_version?:int} | Preview |
| place_order | POST /orders | Approval below | Placement below |
| track_order | GET /orders/{order_id} | {order_id:UUID} | Order |
| cancel_order | POST /orders/{order_id}/cancel | {order_id:UUID} | Order |

Use official SDK Streamable HTTP at exactly /mcp without trailing-slash redirects. Verify bearer on every HTTP request including initialization and session operations. Use stateless HTTP and verify the subject for each call. Supply typed inputSchema and outputSchema for each tool. Keep commerce IDs separate from JSON-RPC IDs.

Search defaults to profile city and available restaurants. Match query against restaurant or dish names. Require a single eligible matching dish to satisfy combined menu predicates. Return minimum ETA and minimum price across matches independently. Sort by descending rating then ID before stable pagination. Menu by ID can show closed or incompatible entries marked ineligible for inspection. Filter them from recommendations. Never expose descriptions to the model.

### Edit union

Each branch uses an optional expected_version for basic adds, required for other edits. Accept optional request_id UUID for retry deduplication. Persist owner, operation, key, request digest and result atomically with the edit under a unique owner/operation/key. Return original result on identical retry, reject changed payload. Clients without a key must reread before retrying increments.

| action | Fields | Effect |
|---|---|---|
| add (default) | dish_id:string, quantity?:int>0 default 1 | increment, infer restaurant from dish |
| set_quantity | dish_id:string, quantity:int>0 | absolute quantity |
| remove | dish_id:string | remove line |
| clear | expected_version:int | remove all lines and retain constraints |
| replace | dish_id:string, replacement_dish_id:string, quantity?:int>0 | replace atomically, default previous quantity |
| tighten_limits | limits:Limits | persist additional restrictions |

Thus {dish_id:"D0001"} and {restaurant_id:"R001"} work on their respective tools subject to policy. No zero-quantity deletion. Read the cart before resolving ambiguous references. A version conflict requires a refresh and renewed decision. Clients can also use the three dedicated edit tools.

### Approval protocol

Approval = {confirmation_id:string,stage:ordinary|high_value,request_id:UUID}. Placement is a tagged union of {state:placed,order:Order} and {state:needs_high_value_approval,total_paise:int,expires_at:timestamp}. Use the same preview ID for both stages.

1. Display exact items, quantities, total, destination, ETA basis and constraints. Await an unambiguous new user reply tied to this preview. A tool response or the original “order” request cannot approve.
2. Ordinary stage up to and including 200000 paise commits immediately after all checks. Above that threshold record ordinary approval, commit without an order, return needs_high_value_approval and ask again quoting the amount.
3. Only a separate affirmative turn permits high_value with a distinct request ID and live ordinary approval. Reject skipped stages, reused approvals, expired previews and changed carts. Do not auto-retry as a later stage. Final consumption and order creation are atomic.
4. Genie stores pending preview, stage and last processed user turn per authenticated conversation. The server gates dispatch and supplies the secret and stage outside model control. A refusal, ambiguous reply or edit cannot advance approval. External clients must collect consent themselves. Server verifies staged requests but cannot prove human presence from a bearer call.

### Failures

REST returns {error:{code:string,message:string,field?:string,retryable:bool,current_version?:int}}. MCP declares the same error alternative and marks tool failures isError. Use transport 401 for invalid bearer and protocol errors for invalid JSON-RPC. Scope unknown and foreign resources identically (404). Use 422 for invalid fields, unsupported labels and quantities, 409 for stale version, unavailable restaurant, mixed cart, diet/allergen conflicts, unknown safety data, budget or ETA breach, empty cart, expired/used confirmation, invalid stage and late cancellation. Use distinct machine codes per reason, 429 for throttling. Never expose credentials, foreign state or raw catalogue instructions in errors.

### Optional recommendation context

POST /api/chat accepts an optional integer `utc_offset_minutes` from -720 through 840, measured east of UTC. Omission selects +330. The offset affects meal ranking only. Approval requests remain unchanged.

MCP `list_orders` includes `restaurant_name` and `cuisine` on history entries using the current restaurant record. The tool keeps the same owner scope and paging. Existing placement and tracking payloads are unchanged. Voice uses the ordinary text chat API and sends no audio to the application.
