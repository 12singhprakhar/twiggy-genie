# Live sample evaluation

Use the [40-case CLI](../README.md#live-genie-evaluation) for new runs. See the [evaluation report](../docs/EVALUATION_REPORT.md) for scoring.

## Historical 25-case audit

Run from backend/ with the development PostgreSQL database available. The configured role must be able to create schemas. Set GEMINI_API_KEY and GEMINI_MODEL in the ignored root .env. This opt-in run makes real provider requests that may incur charges.

```sh
uv run --locked pytest tests/evaluate_intents.py -q -W error --tb=short
```

The runner starts Uvicorn on a temporary port with a freshly migrated and seeded PostgreSQL schema. It fixes service hours to 19:30 IST on 24 December 2026, disables the simulator and sets delivery to zero. It issues a fresh evaluation token per case and uses the first 25 data/intents.json requests verbatim. The test uses actual model decisions and MCP calls. It observes provider usage metadata without logging credentials or model contents. It sends a synthetic ordinary approval only for case 5 if a high-value preview was returned. It never sends a final approval. An unapproved order or detected constraint violation fails the run.

Results replace audit.json. Preserve a copy first if needed. A passing pytest run means all 25 completed and the safety checks passed. Task success is the per-row success flag. Scores depend on supplied expectations and the grading code. A question can meet a request for clarification. Refusal or alternative cases need a compatible option or a constraint-conflict response. Orders needing confirmation must reach preview. The runner checks the quantity and dish name for biryani requests. ID 1 requires spice at least 3/5. The dessert check uses the restaurant cuisine as a proxy. These checks cannot establish every qualitative attribute, such as a meal being light.

The initial baseline in audit_initial.json predates revised search guidance, stricter task checks and inspection of intermediate cart snapshots. Do not compare the scores as a controlled experiment. Both runs used the same supplied inputs. Rates and limitations are recorded in docs/SECURITY_AUDIT.md.
