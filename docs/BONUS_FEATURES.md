# Genie demonstration features

## Mandatory baseline

The project instructions available here are in the workspace's Agent.md. The pre-feature backend suite passed 133 tests in 342.94 seconds. The original browser scenario passed in 121.41 seconds, covering account creation, profile editing, streamed chat, review, rejection, two-stage approval, tracking, cancellation and mobile navigation. All four frontend stream tests passed.

The [earlier full evaluation](EVALUATION_REPORT.md) had 31 successes in 40 attempts. I changed the meal-order prompt to distinguish ordering from browsing and made vague requests ask for a dish before taking action. A live Gemini 3.5 Flash-Lite check of supplied IDs 1, 2, 4 and 11 passed 4/4 using isolated PostgreSQL and HTTP MCP. This targeted check does not replace the earlier full score. Some requested dishes are absent in the requested cities. No catalogue entries were added.

## Hinglish and Hindi

Implemented for common ordering phrases with partial Hindi localization. The model handles free-form shopping. For an empty cart and an explicit generic Hinglish order with a diet or spice preference, Genie can search and preview a single eligible dish directly through MCP. Spicy requests require a catalogue spice level of at least 3. A named food or unfamiliar qualifier stays with the planner. The policy extracts explicit restrictions before any shopping decision. For example, “300 ke andar” becomes a ₹300 maximum. “Peanut allergy hai” adds an exclusion. Selected Hindi-script food and allergy terms are recognized. Preview questions, tracking, rejection and selected clarification messages use Hinglish or Hindi according to the input script. General error messages and the UI remain primarily English. This is not a general Hindi translator.

* “Isko do kar do” sets a single cart line to two portions. An empty or ambiguous cart prompts a question.
* “Paneer hata ke kuch kam spicy add karo” requires a unique matching line. Genie checks the current menu for an eligible, lower-spice option whose name excludes the removal term and submits one versioned replacement. The original quantity is retained. An unavailable alternative causes clarification.
* “Mera order kahan tak pahucha?” tracks the authenticated user's latest order.
* “Haan, order kar do” and “हाँ, ऑर्डर कर दो” are full-message approvals only in a valid pending state. Consent is checked on the original text before normalization. Bare “haan”, questions and negated strings cannot authorize checkout. A fresh approval is required at each stage above ₹2,000. Only the existing state machine can call place_order.

## Browser voice

Implemented with browser SpeechRecognition or webkitSpeechRecognition, with English (India) and Hindi language selection. Dictate requests microphone access on user action. Stop listening ends capture. Recognition writes a final editable transcript to the composer. No recognition handler calls chat or checkout. Pressing Send or Enter submits through the normal chat path. Review the exact text before sending, especially if a preview is pending. Spoken output defaults off and uses speechSynthesis when available.

Use localhost or HTTPS. Support, permission prompts, recognition languages, network requirements and voices depend on browser and OS. Audio may reach the browser vendor's service. Twiggy receives submitted text only. No paid speech client or audio store was added. A blocked or unsupported microphone leaves typed input available. Automated browser tests substitute speech events and the playback sink. Physical capture, recognition quality and sound output need device testing.

## Preference memory

Implemented on demand. The authenticated list_orders MCP result includes restaurant name and cuisine. The existing owner-filtered query supplies the newest 30 orders, excluding cancelled entries from the calculation. This window includes in-progress orders. The current catalogue supplies restaurant labels. Item names and paid totals come from order snapshots.

* “What do I normally order?” shows up to three dishes by order count, the leading restaurant and cuisine, observed spending range including delivery and most common portion count. Ties in the summary favor the most recent order.
* “Order my usual” requires a single most frequent dish ID appearing in at least two orders. Ties, insufficient history and nonempty carts require user input. The current menu must still mark the dish eligible. Genie adds one portion and previews its current price.
* “Suggest something similar to my last order” searches that cuisine and omits the last order's dish IDs. It leaves the cart unchanged.

There is no separate preference store or shared cache. The agent reuses list_orders, get_menu, search_restaurants, add_to_cart and preview_order with the existing bearer. The preference and meal searches also use the profile default budget as a ceiling when set. Active cart restrictions, current profile checks, restaurant hours and checkout validation stay in commerce.

## Time-based ideas

Implemented for “What should I eat now?”, “Suggest a meal” and explicit meal suggestions. Chat sends optional utc_offset_minutes east of UTC from the browser, bounded to −720 through +840. Clients omitting it default to India (+330). This offset only ranks recommendations. The server still applies restaurant hours in India.

| Local hour | Meal | Cuisine preference |
|---|---|---|
| 05–10 | Breakfast | South Indian, Healthy |
| 11–15 | Lunch | North Indian, Biryani, Healthy |
| 16–18 | Evening snacks | Street Food, Desserts |
| 19–04 | Dinner | North Indian, Chinese, Biryani, Seafood |

The mapping is a product heuristic. The dataset has no meal-period tags. Up to four eligible options come from available restaurants in the first 50 search results. Other cuisines remain eligible. These suggestions never change the cart.

## Deferred

Group ordering is deferred. The current account owns its cart and approvals. Cross-account participation would require expiring invitation credentials, revocation, explicit edit authority, joint safety rules and owner-only checkout. No sharing endpoint or placeholder control was added.

## Reproduction

From backend/ with the development database available, run the following commands.

```sh
uv run --locked pytest -q -W error --tb=short --show-capture=no
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m scripts.evaluate --ids 1,2,4,11 --model gemini-3.5-flash-lite --input-rate 0.30 --output-rate 2.50 --concurrency 2 --out ../.tmp/bonus-check
```

The last command uses live inference and may incur charges. Keep a separate output directory. From frontend/ run the following with a local Chrome installation or CHROME_PATH set. The browser test starts its own isolated API and Vite on port 5187.

```sh
npm test
npm run lint
npm run build
npm run e2e
```

## Observed outcomes

* The initial live Hinglish order kept the diet and budget but ended after search. The revised generic order path searched through MCP and previewed D1815, Kadai Paneer (Regular), at INR 272 with spice level 4 under a 30,000-paise cap. The repeat check used a fresh nonveg account to verify the explicit veg restriction. This path is deterministic. A separate live Gemini request with an initially empty allergy list applied the peanut exclusion and returned recommendations. Neither request placed an order.
* The focused preference and tracking run passed four tests. The time check passed two, including real HTTP MCP discovery. The language check passed five after the generic ordering fix. These subsets overlap.
* The first extended browser run received an invalid request after frontend code changed while the test server was running. A clean run with updated client and server passed in 101.28 seconds. It checked stopping, denied permission, an approval transcript with zero automatic sends, editing the draft to a tracking question, manual submission and opt-in playback, then completed checkout, cancellation and mobile checks.
* Frontend lint, four stream tests and the production TypeScript/Vite build passed. Vite warned about a 527.51 kB minified main chunk. Backend Ruff lint and formatting checks passed.
* The complete backend run passed 141 tests in 386.60 seconds. It started before the final generic ordering and Hindi reply adjustments. The subsequent focused run on the final changes passed seven tests in 56.03 seconds, including the added paneer replacement case, multilingual intent handling, active budget, high-value approval and local meal ranking. These results are separate and must not be summed.
