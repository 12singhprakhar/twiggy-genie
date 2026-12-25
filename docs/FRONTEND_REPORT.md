# Twiggy web application · 25 December 2026

## Screens and data

- Guests can sign up or sign in. The app uses POST /api/auth/signup and /api/auth/login, then verifies the bearer with GET /api/auth/me. A protected request returning 401 clears the tab session and returns the user to sign-in.
- Signup and Profile use the six supplied cities, four diets and seven canonical allergens. GET and PATCH /api/profile provide the address, optional coordinates and preferred budget. The schema has no display name. City estimates are labelled. A change of address clears the previous pin in the form.
- The workspace includes recent chats, Genie, Explore, Orders, settings and a live cart. Small screens use separate navigation and cart drawers. Service diagnostics remain at /status.
- Conversation creation, listing, retrieval and deletion use /api/conversations. The list includes a title from the first user message. Authenticated POST /api/chat streams assistant text, tool activity, recommendations, cart snapshots, approval prompts, order events and errors. The user can stop a stream and review a failed message before resending. Server history restores text and current preview state. Tool traces and structured cards are transient.
- Explore uses /api/restaurants and /api/restaurants/{id}/menu. Recommendation cards use the new recommendations event with eligible MCP results. No description HTML is rendered. Local SVG illustrations and category icons stand in for missing photographs.
- Cart changes use GET /api/cart, POST /api/cart/items and POST /api/cart/limits. The browser uses versioned commands, integer paise and authoritative snapshots. A cart cap includes delivery. The profile budget is advisory. Conversation restrictions can further tighten a cap.
- Review sends a preview request through Genie. Approve and reject send the current challenge to /api/conversations/{id}/confirm. The browser has no direct order placement call. Expired approvals require a fresh preview. Above INR 2,000 a separate warning and second approval are required.
- Orders uses paged /api/orders, owner-scoped details and cancellation. Authenticated /api/orders/{id}/stream updates tracking. The client falls back to polling every five seconds if the stream ends before a terminal state. It never fabricates progress.

## Verification

The backend regression suite passed 112 tests in 412.95 seconds, including a scripted-provider recommendation event check using actual MCP and PostgreSQL. The first headless Chrome flow passed in 115.95 seconds using Playwright, Vite and a separate Uvicorn process with real catalogue records, an isolated migrated schema and a fixed dinner time.

That browser run created an account, signed out and back in, saved a profile, streamed a latest-order question, expanded tool activity, discovered a dish, increased quantity, rejected a preview, reviewed again and placed a simulated INR 686 order. It opened tracking, cancelled the eligible order and checked mobile navigation, cart and viewport overflow. Desktop and mobile screenshots were reviewed. This run exercised deterministic Genie commands without an LLM.

The extended npm run e2e test passed in 199.09 seconds. It rejected the two-portion preview, increased the quantity to six (INR 2,058), checked for the high-value challenge with no order card after the first approval, then approved again, tracked and cancelled the simulated order. The browser test used 1440 × 930 and 390 × 844 viewports.

Separately, the local Compose deployment received a synthetic vegetarian Chennai request with a peanut exclusion and INR 500 cap. The configured Gemini integration returned MCP activity, a cart limit update, restaurant search, recommendations, text_delta and done. The test conversation was deleted. The temporary evaluation account expires automatically. No placement was requested. This verified one live recommendation through the API, not a full model-driven checkout or evaluation of all sample intents.

| Check | Result |
|---|---|
| npm run typecheck and npm run lint | Passed |
| npm test | Four passed covering split UTF-8, framing, early disconnect and malformed JSON |
| npm run build | Passed in 16.03 seconds. The main JavaScript chunk was 527.51 kB minified and 151.52 kB gzipped. The lazy workspace was 32.40 kB minified. |
| Local services | Frontend HTTP 200, healthy backend and PostgreSQL, Alembic 0005 at head |

Vite reported its 500 kB chunk size advisory. Node 22.14 ran the checks but emitted engine warnings for tooling dependencies. Use Node 22.18 or later for a supported install.

## Operational limits

The tab bearer is accessible to scripts on the same origin. Keep the application on a trusted origin and use HTTPS outside local development. Provider keys stay on the backend. No catalogue image URLs or tool durations are supplied. A dropped stream may follow a committed action, so the UI never automatically repeats a mutation. Check cart and order history before retrying. Load testing, proxy buffering, cross-browser testing and a full accessibility audit remain outstanding.
