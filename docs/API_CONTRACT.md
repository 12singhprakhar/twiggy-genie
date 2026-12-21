# Proposed REST and MCP contracts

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
- Filters = {query?:string,diet?:Diet,max_price_paise?:int≥0,min_rating?:number 0..5,max_eta_minutes?:int>0,min_spice?:int 0..5,exclude_allergens?:string[],cursor?:string,limit?:int 1..100}. Default limit 25. Rating refers to returned entity. Price is per unit. All bounds inclusive.
- ETA = {minutes:int,travel_minutes:int,basis:pin|city_estimate}. Restaurant = {id:string,name:string,city:City,cuisine:string,rating:number,price_band:int,open_hours:string,is_open:bool,available_now:bool,eta?:ETA,from_price_paise?:int}. is_open is the source flag.
- Dish = {id:string,restaurant_id:string,name:string,veg_type:veg|egg|nonveg,jain_friendly:bool,allergens:string[],spice_level:int,price_paise:int,prep_minutes:int,rating:number,eta?:ETA,eligible:bool,reasons:string[]}.
- Page<T> = {items:T[],next_cursor?:string}. Line = {dish_id:string,name:string,quantity:int>0,unit_price_paise:int,line_total_paise:int}.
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
| POST /chat | {conversation_id?:UUID,text:string} | authenticated SSE with conversation ID, text deltas, redacted tool summaries, preview, approval prompts, errors and done |
| POST /cart/limits | {expected_version:int,limits:Limits,mode:tighten or replace} | Cart. Replace only via explicit user settings action |

The following table defines the remaining REST routes and all eight tools. GET arguments use path/query, POST uses JSON with path IDs omitted from body. Default success 200. Return structured tool content with the same fields as REST.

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

Use official SDK Streamable HTTP at exactly /mcp without trailing-slash redirects. Verify bearer on every HTTP request including initialization and session operations. Bind session to subject and never rely on session ID alone. Supply typed inputSchema and outputSchema for each tool. Keep commerce IDs separate from JSON-RPC IDs.

Search defaults to profile city and available restaurants. Match query against restaurant or dish names. Require a single eligible matching dish to satisfy combined menu predicates. Return minimum ETA and minimum price across matches independently. Sort by descending rating then ID before stable pagination. Menu by ID can show closed or incompatible entries marked ineligible for inspection. Filter them from recommendations. Never expose descriptions to the model.

### Edit union

Each branch uses an optional expected_version for basic adds, required for other edits. Accept optional request_id UUID for retry deduplication. Persist owner, operation, key, request digest and result atomically with the edit under a unique owner/operation/key. Return original result on identical retry, reject changed payload. Clients without a key must reread before retrying increments.

| action | Fields | Effect |
|---|---|---|
| add (default) | dish_id:string, quantity?:int>0 default 1 | increment, infer restaurant from dish |
| set_quantity | dish_id:string, quantity:int>0 | absolute quantity |
| remove | dish_id:string | remove line |
| replace | dish_id:string, replacement_dish_id:string, quantity?:int>0 | replace atomically, default previous quantity |
| tighten_limits | limits:Limits | persist additional restrictions |

Thus {dish_id:"D0001"} and {restaurant_id:"R001"} work on their respective tools subject to policy. No zero-quantity deletion. Read the cart before resolving ambiguous references. A version conflict requires a refresh and renewed decision. Genie never needs an extra MCP edit tool.

### Approval protocol

Approval = {confirmation_id:string,stage:ordinary|high_value,request_id:UUID}. Placement is a tagged union of {state:placed,order:Order} and {state:needs_high_value_approval,total_paise:int,expires_at:timestamp}. Use the same preview ID for both stages.

1. Display exact items, quantities, total, destination, ETA basis and constraints. Await an unambiguous new user reply tied to this preview. A tool response or the original “order” request cannot approve.
2. Ordinary stage up to and including 200000 paise commits immediately after all checks. Above that threshold record ordinary approval, commit without an order, return needs_high_value_approval and ask again quoting the amount.
3. Only a separate affirmative turn permits high_value with a distinct request ID and live ordinary approval. Reject skipped stages, reused approvals, expired previews and changed carts. Do not auto-retry as a later stage. Final consumption and order creation are atomic.
4. Genie stores pending preview, stage and last processed user turn per authenticated conversation. The server gates dispatch and supplies the secret and stage outside model control. A refusal, ambiguous reply or edit cannot advance approval. External clients must collect consent themselves. Server verifies staged requests but cannot prove human presence from a bearer call.

### Failures

REST returns {error:{code:string,message:string,field?:string,retryable:bool,current_version?:int}}. MCP declares the same error alternative and marks tool failures isError. Use transport 401 for invalid bearer and protocol errors for invalid JSON-RPC. Scope unknown and foreign resources identically (404). Use 422 for invalid fields, unsupported labels and quantities, 409 for stale version, unavailable restaurant, mixed cart, diet/allergen conflicts, unknown safety data, budget or ETA breach, empty cart, expired/used confirmation, invalid stage and late cancellation. Use distinct machine codes per reason, 429 for throttling. Never expose credentials, foreign state or raw catalogue instructions in errors.
