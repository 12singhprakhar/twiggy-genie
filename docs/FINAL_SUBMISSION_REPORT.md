# Twiggy Genie final submission

**PASS — public evaluation readiness, 26 December 2026**

[Application](https://twiggy-genie-x82s.onrender.com/) · [Health](https://twiggy-genie-x82s.onrender.com/health) · [Readiness](https://twiggy-genie-x82s.onrender.com/ready) · [Source](https://github.com/12singhprakhar/twiggy-genie)

| Evaluator setting | Value |
|---|---|
| Evaluation token | POST https://twiggy-genie-x82s.onrender.com/api/eval/token |
| Transport | Streamable HTTP |
| Endpoint | `https://twiggy-genie-x82s.onrender.com/mcp` |
| Authentication | Authorization header with Bearer followed by one space and the evaluation token |

Use the [evaluation instructions](../README.md#get-a-public-evaluation-token) to create a fresh account. Keep the same token throughout a scenario. An unauthenticated browser navigation to /mcp returns 401 by design.

## Mandatory tool verification

The official Python client connected over public HTTPS. The existing deployment check and supplemental SDK checks exercised every mandatory tool successfully.

| Tool | Public result |
|---|---|
| search_restaurants | Returned eligible, open Mumbai options under the specified cap. |
| get_menu | Confirmed the selected dish belonged to the restaurant and was eligible. |
| add_to_cart | Added one portion. Separate probes rejected diet, allergy and budget conflicts. |
| view_cart | Matched the mutation result. Another identity had a different empty cart. |
| preview_order | Returned the current cart and payable total for review. |
| place_order | Placed a simulated ₹231 order after approval. Invalid, foreign, stale and reused approvals failed. |
| track_order | Owner saw PLACED with matching total. Another user was denied. |
| cancel_order | Owner cancellation returned CANCELLED on a separate order. Another user was denied. |

The four additional tools update_cart_item, remove_from_cart, clear_cart and list_orders were also exercised. Editing the cart invalidated the previous preview.

## End-to-end evidence

The deployed UI passed synthetic signup, login, profile changes, streamed chat, cart edits, rejection, high-value two-step approval, tracking and cancellation in Chrome. Public chat emitted incremental events for a deterministic recommendation and for a Gemini-backed request. The database readiness endpoint returned ready. See the [deployment report](DEPLOYMENT_REPORT.md) for the command, timings and scope.

The [earlier evaluation](EVALUATION_REPORT.md) measured 31/40 successful supplied intents and zero observed constraint violations in its post-fix run. It used isolated infrastructure. Those metrics were not remeasured on Render. The readiness verdict concerns the verified public evaluation flows. It does not guarantee every natural-language request succeeds.

Restaurant hours are enforced in India time. A closed catalogue can leave no eligible result. Retry during service hours without weakening the profile. No live database administration, paid provisioning, availability benchmark or manual Inspector verification was performed during this check.
