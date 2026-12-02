# M1 evaluation readiness v4 — provider recovery

**Date:** 2026-12-02  
**Status:** **HOLD at provider preflight stage 3.** The new OpenAI credential works for generic synthetic completion and function calling. The Query Processor test was rejected by automatic approval review because it would transmit repository-derived application instructions to OpenAI. No evaluation database clone or runtime agent call was started in this V4 attempt.

## Provider preflight results

The local preflight script is `eval/provider_preflight.py`. It loads `OPENAI_API_KEY` from the local `.env`, forces the same provider/model as `serve_text_eval.py` (`openai`, `gpt-5-nano`), disables response storage, and logs only stage, provider, model, status and a sanitized error category.

| Stage | Result | Evidence |
|---|---|---|
| 1. Minimal completion | **PASS** | Real request to OpenAI Responses API using synthetic text (“Reply with exactly: OK”); response shape validated. |
| 2. Synthetic function call | **PASS** | Real strict `echo_probe` function call with synthetic argument `probe-1`; expected function-call name and argument validated. |
| 3. Query Processor structured output | **BLOCKED by approval review** | Would send the code-defined Query Processor instructions and synthetic query/context to OpenAI. Auto-review rejected this specific egress, stating that synthetic provider testing did not specifically authorize exporting internal application instructions. No retry or indirect route was attempted. |
| 4. Single-turn runtime agent | **NOT RUN** | Stopped at the first blocked stage. |
| 5. Multi-session integration | **NOT RUN** | Stopped at the first blocked stage. |
| 6. Public sample paired smoke | **NOT RUN** | Stopped at the first blocked stage. |

No provider fallback occurred. No key, provider response body, application prompt, customer information, or raw tool arguments were written to the diagnostic output. No API process was started. The previous runs and databases remain preserved; no new DB clone was created.

## Files changed

- Added `eval/provider_preflight.py` with staged, synthetic OpenAI diagnostics and sanitized output.
- No frozen data, split, catalog, policy, evaluator, Dev/Live DB, or existing evaluation run was changed.

## Required user decision

To continue at stage 3, explicitly authorize sending the Query Processor's repository-defined instructions to OpenAI for this test. Without that authorization, the next safe option is to change the diagnostic to a generic synthetic JSON-schema request that does not use repository instructions; that would test provider structured output but would not verify the actual Query Processor. The actual agent and paired PostgreSQL smoke remain unverified either way until stage 3 and stage 4 pass.

## Commands

Run the completed synthetic stages independently:

```bash
./.venv/Scripts/python.exe -m eval.provider_preflight --from-stage completion --through-stage completion
./.venv/Scripts/python.exe -m eval.provider_preflight --from-stage function_call --through-stage function_call
```

After authorization, run the actual Query Processor test:

```bash
./.venv/Scripts/python.exe -m eval.provider_preflight --from-stage query_processor --through-stage query_processor
```

Do not create fresh evaluation arms until provider preflight stage 3 passes. If it does pass, clone from the already verified seed using a new run ID, then run both API arms and the public sample smoke as specified in `m1_eval_readiness_report_v3.md`; do not reuse any run with unresolved execution state.
