# M1 evaluation pipeline readiness v3

**Date:** 2026-12-02  
**Decision:** **HOLD.** The RAG snapshot restore and local checks pass. PostgreSQL-backed public smoke did not reach a completed assistant turn because both configured providers failed. Do not run or score the 27 frozen scenarios yet.

## Status

| Area | Status | Evidence and limits |
|---|---|---|
| RAG snapshot restore | **PASS** | Copied from the verified Baseline snapshot into `btc_m1_seed_m1v2smoke_1202b`; source Baseline and Full fingerprints matched. Target readback matched the source: 14 documents, 97 chunks, 97 embeddings, 384 dimensions, same active corpus/model revision/chunking. Only `rag.*` tables were copied; no customer, session, memory, order, transcript, or gold rows were read or copied. Copy manifest: `reports/eval/m1v2smoke_1202b/rag_snapshot_manifest.json`. No model download or embedding recomputation was needed. |
| Seed and arm initialization | **PASS** | Seed was cloned to separate Full and Baseline databases. Read-only probes showed matching catalog/RAG/policy fingerprints and zero calls, turns, facts, orders, or Memory sessions before replay. Public smoke runs were later kept separate; failed run databases were not reset. |
| Historical business adapter | **UNIT PASS / E2E BLOCKED** | The eval-only adapter calls reference mock functions, binds scenario date/customer, and exposes catalog, inventory, quote, promotion and order operations. Adapter parity/ownership/isolation tests pass. Public smoke failed before an assistant turn could exercise these tools, so PostgreSQL-backed historical parity is not proven end-to-end. |
| Canonical order arguments and trace | **PARTIAL** | Effective runtime arguments are recorded and order assertion matching has synthetic positive/negative tests. Public trace masks phone/address; exact identity/address assertions therefore fail closed on export. No protected raw-PII scoring path was implemented without explicit authorization. |
| Independent annotation | **PARTIAL / BLOCKED** | `eval/annotate_trace.py` creates an evidence-bearing draft from raw trace and does not read scenario gold. Unverified `facts_used` and guardrail judgments remain null. No completed smoke trace exists to annotate; no annotation was marked reviewed. LLM extraction, judge provenance, and human review remain outstanding. |
| Latency protocol | **CODE PASS / LIVE EVIDENCE BLOCKED** | Uses monotonic timestamps. For this buffered non-streaming endpoint, the BTC guide defines TTFT as total response time; provider first-text time remains diagnostic only. Session-start measurement includes the Call Brief freshness check. Score preparation excludes the first three warm-up rows once, by nulling their latency only in derived evaluator input. No successful public run exists to provide measured latency results. |
| Sequential replay and Memory | **BLOCKED** | Runner order is sequential and the clones are isolated, but provider failures occurred before turn completion. There is no PostgreSQL evidence yet that Full wrote/read Memory across calls, Baseline skipped cross-session Memory, or order state behaved across a completed multi-call scenario. |
| Public sample | **FAIL / BLOCKED** | Attempts on `m1v2smoke_1202b` through `m1v2smoke_1202e` were preserved. OpenAI returned 401 `expired_secret_key`; Gemini returned upstream HTTP 400 in the runtime agent path. The final attempt (`m1v2smoke_1202e`) recorded 0/39 turns for each arm and `needs_reconciliation`; the runner must not resume an unresolved run. No sample metrics or score were produced. |
| Frozen set / scoring gate | **NOT RUN** | Frozen scenarios, manifest, split, catalog, policy and reference evaluator were not modified. No full 27-scenario replay, annotation export, or scoring was run. Existing score gate remains enabled. |

## Changes made

- Added `eval/copy_rag_snapshot.py`: read-only source snapshots, Baseline/Full parity, schema/model/dimension checks, transactional RAG-only copy, target readback verification, idempotent identical-target handling, and progress/manifest artifacts.
- Updated `eval/prepare_text_eval.py` to restore the verified RAG snapshot rather than rerunning dense ingestion and recomputing embeddings.
- Added `eval/clone_eval_arms.py` to create fresh, isolated paired databases from an existing clean seed without deleting previous runs.
- Updated `eval/run_eval.py` for BTC buffered-response TTFT=total, monotonic Call Brief timing, separate diagnostic provider-first-text timing, and one-time warm-up exclusion in derived scoring input. Prepared manifests alone no longer count as prior execution artifacts.
- Added a selectable provider option in `eval/serve_text_eval.py` and sanitized provider failure logging in `src/agent/api.py`; logs contain status codes, not prompts, credentials, or provider response bodies.
- Updated trace schema and tests for the latency fields. Added synthetic order assertion and redacted-export fail-closed tests in `tests/test_m1_scoring_privacy.py`.
- Updated latency tests after finding two stale assertions that expected buffered TTFT to be null and expected separate TTFT evidence for non-streaming output.

## Test results

- `tests/test_m1_eval_routing.py`: **11 passed**.
- `tests/test_m1_eval_business_adapter.py`: **4 passed**.
- `tests/test_live_mcp.py`: **8 passed**.
- `tests/test_prepare_m1_dataset.py -k "not actual_split_and_candidate_trajectories_are_customer_isolated"`: **12 passed, 1 deselected**. The excluded test requires absent `data/processed/conversations_clean.json`.
- `tests/test_m1_scoring_privacy.py`: **2 passed**.
- `compileall` on edited runner, API, adapter, MCP and annotation modules: **PASS**.
- `git diff --check`: **PASS**.
- PostgreSQL RAG restore/readback: **PASS**. Public sample PostgreSQL E2E: **FAILED before first assistant response**, as described above.

## Blockers and safeguards

1. Replace or repair the expired OpenAI credential, or resolve the Gemini runtime HTTP 400 through an approved diagnostic. Preserve failed run artifacts; use a new run ID after provider configuration is fixed.
2. The attempted Gemini diagnostic that would transmit the application’s internal `INSTRUCTIONS` and runtime tool schema to Google was rejected by automatic approval review because the user had not authorized that sensitive code-derived external payload. I did not retry or route it indirectly. Approval is needed before sending that specific payload; a safer local or redacted diagnostic is preferred.
3. No complete agent traces exist yet, so fact-level memory writes, Full retrieval, Baseline isolation, sequential order behavior, annotation quality, and actual measured latencies are not integration-verified.
4. Phone and address are redacted in exported traces. Exact raw identity/address matching remains blocked unless BTC policy explicitly authorizes protected local scoring. Current behavior fails closed; no gold values are inserted into traces.
5. Annotation export and scoring remain blocked until traces have independent evidence-backed annotations, reviewed latency evidence, and all required fields. Null values remain unresolved rather than being filled to pass.

## Run and database handling

The existing seed `btc_m1_seed_m1v2smoke_1202b` now contains the verified RAG snapshot and was retained. Four run directories (`m1v2smoke_1202b`, `m1v2smoke_1202c`, `m1v2smoke_1202d`, `m1v2smoke_1202e`) and their failed-attempt evidence were retained; none was reset or dropped. The final API processes were stopped. Dev and Live databases were not changed. Use `eval.clone_eval_arms` to clone a new paired run from the retained clean seed; do not reuse a run with unresolved execution state.

`DATABASE_URL` supplies the PostgreSQL endpoint/credentials to preparation. `BASELINE_DSN` and `FULL_DSN` are for direct role-specific routing. For an evaluation run prepared through the manifest, start each API with `--dsn-source manifest`; the run manifest points each role at its own clone. Do not combine direct DSNs with manifest routing for the same run.

## Git Bash commands

After fixing provider configuration, choose a fresh run ID and create fresh arms from the verified seed:

```bash
run_id=m1v3smoke_1202f
./.venv/Scripts/python.exe -m eval.clone_eval_arms --run-id "$run_id" --seed-run-id m1v2smoke_1202b
```

Start the two API arms in separate Git Bash terminals:

```bash
./.venv/Scripts/python.exe -m eval.serve_text_eval --run-id m1v3smoke_1202f --role baseline --dsn-source manifest --provider openai
```

```bash
./.venv/Scripts/python.exe -m eval.serve_text_eval --run-id m1v3smoke_1202f --role full --dsn-source manifest --provider openai
```

Run only the public-sample smoke until it completes all expected turns and confirms database isolation:

```bash
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/public_sample --run-id m1v3smoke_1202f --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002 --smoke
```

The commands below are **not cleared to run yet**. Run them only after successful integration replay, independent annotation of every required field, approved privacy handling for exact assertions, and a passing score gate:

```bash
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202f --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202f --export-reviewed
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202f --score-only
```
