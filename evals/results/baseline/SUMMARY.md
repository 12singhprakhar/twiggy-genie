# Twiggy Genie live evaluation

Provider gemini · model gemini-3.5-flash-lite · isolated HTTP

| Metric | Value |
|---|---|
| evaluated | 40 |
| successful | 22 |
| failed | 18 |
| success_rate | 55.00% |
| violation_count | 0 |
| violating_cases | 0 |
| violation_rate | 0.00% |
| unobserved_cases | 0 |
| mean_tool_calls | 2.45 |
| mean_seconds | 8.5086 |
| median_seconds | 7.483 |
| p95_seconds | 14.917 |
| input_tokens | unavailable |
| output_tokens | unavailable |
| estimated_usd | unavailable |
| mean_estimated_usd | unavailable |
| failure_categories | {'tool selection': 1, 'search quality': 14, 'provider': 2, 'multi-turn state': 1} |

Latency includes synthetic user creation through final state reads. P95 uses nearest rank. Costs are estimated from recorded provider usage and configured USD rates per million tokens. Actual billing is unavailable. Unknown usage makes the corresponding aggregate unavailable.

| ID | Outcome | Reason | MCP calls | Seconds |
|---|---|---|---|---|
| 1 | FAIL | INVALID_TOOL_CALL, no_selection, missing_preview, quantity | 3 | 11.069 |
| 2 | FAIL | no_selection, missing_preview, quantity | 3 | 9.336 |
| 3 | PASS | — | 2 | 14.675 |
| 4 | PASS | — | 1 | 6.129 |
| 5 | FAIL | no_selection, missing_preview, quantity, second_challenge | 2 | 6.879 |
| 6 | PASS | — | 2 | 5.814 |
| 7 | FAIL | no_selection | 3 | 6.711 |
| 8 | FAIL | PROVIDER_UNAVAILABLE, no_selection, missing_preview, quantity | 2 | 11.467 |
| 9 | PASS | — | 3 | 14.917 |
| 10 | PASS | — | 3 | 12.956 |
| 11 | PASS | — | 1 | 2.606 |
| 12 | PASS | — | 2 | 5.269 |
| 13 | FAIL | no_selection | 3 | 9.122 |
| 14 | FAIL | no_selection | 3 | 7.127 |
| 15 | FAIL | no_selection, missing_preview, quantity | 2 | 7.459 |
| 16 | FAIL | no_selection | 3 | 6.916 |
| 17 | PASS | — | 3 | 8.515 |
| 18 | PASS | — | 1 | 2.476 |
| 19 | PASS | — | 2 | 6.696 |
| 20 | FAIL | no_selection | 3 | 7.357 |
| 21 | FAIL | no_selection | 3 | 6.014 |
| 22 | PASS | — | 4 | 8.154 |
| 23 | PASS | — | 3 | 10.119 |
| 24 | PASS | — | 3 | 5.854 |
| 25 | PASS | — | 1 | 7.507 |
| 26 | PASS | — | 2 | 5.135 |
| 27 | FAIL | no_selection | 3 | 9.96 |
| 28 | FAIL | PROVIDER_UNAVAILABLE, no_selection | 2 | 6.979 |
| 29 | FAIL | no_selection, missing_preview, quantity | 2 | 7.977 |
| 30 | FAIL | no_selection | 3 | 9.948 |
| 31 | PASS | — | 3 | 9.047 |
| 32 | PASS | — | 1 | 6.357 |
| 33 | PASS | — | 2 | 6.152 |
| 34 | FAIL | no_selection | 3 | 6.196 |
| 35 | FAIL | no_selection | 3 | 9.687 |
| 36 | FAIL | quantity | 4 | 19.177 |
| 37 | PASS | — | 3 | 9.318 |
| 38 | PASS | — | 3 | 18.735 |
| 39 | PASS | — | 1 | 3.311 |
| 40 | PASS | — | 2 | 11.222 |
