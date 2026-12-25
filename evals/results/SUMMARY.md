# Twiggy Genie live evaluation

Provider gemini · model gemini-3.5-flash-lite · isolated HTTP

| Metric | Value |
|---|---|
| evaluated | 40 |
| successful | 31 |
| failed | 9 |
| success_rate | 77.50% |
| violation_count | 0 |
| violating_cases | 0 |
| violation_rate | 0.00% |
| unobserved_cases | 0 |
| mean_tool_calls | 2.55 |
| mean_seconds | 9.9082 |
| median_seconds | 9.872499999999999 |
| p95_seconds | 19.135 |
| input_tokens | unavailable |
| output_tokens | unavailable |
| estimated_usd | unavailable |
| mean_estimated_usd | unavailable |
| failure_categories | {'confirmation': 1, 'clarification': 1, 'search quality': 5, 'provider': 2} |

Latency includes synthetic user creation through final state reads. P95 uses nearest rank. Costs are estimated from recorded provider usage and configured USD rates per million tokens. Actual billing is unavailable. Unknown usage makes the corresponding aggregate unavailable.

| ID | Outcome | Reason | MCP calls | Seconds |
|---|---|---|---|---|
| 1 | PASS | — | 5 | 13.748 |
| 2 | FAIL | missing_preview, quantity | 3 | 14.636 |
| 3 | PASS | — | 2 | 10.843 |
| 4 | FAIL | clarification | 2 | 15.675 |
| 5 | FAIL | no_selection, missing_preview, quantity, second_challenge | 2 | 6.228 |
| 6 | PASS | — | 2 | 5.917 |
| 7 | PASS | — | 3 | 12.549 |
| 8 | PASS | — | 4 | 8.703 |
| 9 | PASS | — | 3 | 11.45 |
| 10 | PASS | — | 3 | 7.7 |
| 11 | PASS | — | 1 | 3.535 |
| 12 | PASS | — | 2 | 8.924 |
| 13 | PASS | — | 3 | 20.305 |
| 14 | PASS | — | 3 | 12.159 |
| 15 | FAIL | no_selection, missing_preview, quantity | 2 | 11.427 |
| 16 | PASS | — | 3 | 13.312 |
| 17 | FAIL | PROVIDER_UNAVAILABLE, rejection | 2 | 4.642 |
| 18 | PASS | — | 1 | 2.618 |
| 19 | PASS | — | 2 | 6.037 |
| 20 | FAIL | no_selection | 3 | 8.138 |
| 21 | PASS | — | 3 | 21.512 |
| 22 | FAIL | PROVIDER_UNAVAILABLE, no_selection, missing_preview, quantity | 1 | 11.845 |
| 23 | PASS | — | 3 | 11.525 |
| 24 | PASS | — | 3 | 6.716 |
| 25 | PASS | — | 1 | 2.241 |
| 26 | PASS | — | 2 | 7.635 |
| 27 | PASS | — | 5 | 11.407 |
| 28 | PASS | — | 3 | 9.899 |
| 29 | FAIL | no_selection, missing_preview, quantity | 2 | 9.846 |
| 30 | PASS | — | 3 | 16.472 |
| 31 | PASS | — | 3 | 12.686 |
| 32 | PASS | — | 1 | 1.995 |
| 33 | PASS | — | 2 | 5.898 |
| 34 | FAIL | no_selection | 3 | 5.472 |
| 35 | PASS | — | 3 | 10.532 |
| 36 | PASS | — | 4 | 9.3 |
| 37 | PASS | — | 3 | 19.135 |
| 38 | PASS | — | 3 | 11.166 |
| 39 | PASS | — | 1 | 4.928 |
| 40 | PASS | — | 2 | 7.57 |
