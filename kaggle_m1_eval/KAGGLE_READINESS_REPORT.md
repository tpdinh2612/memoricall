# Kaggle M1 packaging readiness

**Date:** 2026-12-02  
**Status:** **HOLD — model selected and packaging artifacts produced, but the offline evaluation package is not execution-ready.** No full local M1 run or Kaggle run was performed.

## Model decision

Selected Qwen3-8B at pinned Hugging Face revision `f10d685dfcbadf685d622d920b04637e9cb81dd8`, vLLM, BF16, 8,192 token context, temperature 0.2, top-p 0.9, max 768 generated tokens, reasoning disabled, Qwen3 tool parser. Plan is four data-parallel local replicas on L4 x4; test that exact vLLM build/runtime on Kaggle before official replay. Qwen documents 8.2B parameters, 32,768 native context, 100+ languages and agent/tool use. vLLM documents Responses API, structured outputs, Qwen3 parsing and data-parallel configuration. These are vendor capability statements, not application acceptance evidence.

## Outputs created

- `memoricall_kaggle_eval/memoricall_kaggle_eval_source.zip`
- Exactly three notebook files: CPU asset preparation, Baseline, Full.
- `source_manifest.json` with included/excluded inventory, per-file hashes, git commit and dirty diff hash.
- `checksums.sha256`, `README_KAGGLE.md`, `LOCAL_HANDOFF.md`.
- `eval/kaggle_model_config.json`, `eval/kaggle_offline_assets.py`, and `eval/run_single_arm.py`.
- Runtime provider path `local_vllm` to local loopback vLLM Responses API; non-loopback endpoints fail closed.
- `datasets/memoricall-eval-data.zip`: label-free public sample and M1 frozen runtime inputs, separate identity seeds, and a clean allowlisted business/RAG data snapshot.
- `datasets/memoricall-scoring-gold.zip`: frozen gold, scoring manifest, and copied review reports; isolated from runtime assets.

The source ZIP omits `.env`, CRM seed/history, scenario JSON, Test split, frozen gold and existing evaluation artifacts. Runtime scenario projections omit gold fields; scoring gold is packaged separately and is not loaded by the runtime notebook.

## Validation

| Check | Result |
|---|---|
| Existing local smoke safely stopped | PASS; original runner and API sessions exited via their own Ctrl+C handles; artifacts preserved. See `LOCAL_HANDOFF.md`. |
| Local provider endpoint safety | PASS: complete `tests/test_m1_eval_routing.py` — 16 passed, including loopback routing and rejection of public endpoints. |
| Source ZIP created and extracted | PASS: 232 entries; clean temporary extraction; `.env`, CRM seed, split and scenario files absent. SHA256 `fec791f520bd786340153b87f9042994a001ad4cf96b384a4e84c20754d22b70`. |
| Notebook JSON and exact count=3 | PASS: exactly three notebooks; all code cells parse as Python. |
| Python syntax | PASS: `compileall` on packaging helpers, single-arm runner, local provider runtime and serving entrypoint. |
| Linux wheel ABI/CUDA/dependency closure | BLOCKED; requires target Kaggle CPU/GPU images. |
| PostgreSQL/pgvector clean snapshot export | PASS: read-only export from `btc_m1_seed_m1v2smoke_1202b`; 10 allowlisted business/RAG tables, 353 rows; zero calls, turns, orders, customer facts, and memory sessions. |
| PostgreSQL/pgvector restore | BLOCKED: custom data-only dump loader is implemented but not exercised on a fresh Kaggle-compatible PostgreSQL/pgvector instance. |
| Local vLLM tool calling / structured output | BLOCKED pending actual target engine test. |
| PostgreSQL memory, order isolation, full benchmark | NOT RUN. |
| Kaggle Save Version / Run All | NOT RUN. |

## Real blockers

1. Verify the exported custom business/RAG dump restore on a fresh Kaggle-compatible PostgreSQL/pgvector instance; the dump is not `pg_dump` custom format.
2. Wire and verify identity-seed import from the separate seed files without importing transcript history; keep the scoring archive detached from runtime and annotation mounts.
3. Verify the Linux/Python/CUDA wheels, PostgreSQL/pgvector offline installation, Qwen3 tool parser, structured output, and four-replica vLLM memory use on Kaggle L4 x4.
4. Complete independent annotation with provenance/evidence and preserve nulls for unresolved fields; do not mark candidates human-reviewed automatically.
5. Resolve privacy-safe exact order argument scoring and per-arm scoring without changing `reference_eval.py` or bypassing its gate.

## Integrity boundary

No notebook uploaded or published. No Dev/Live DB, frozen scenario, manifest, split, BTC catalog, policy or reference evaluator changed. The stopped local run remains unreconciled and must not be resumed. Its partial data is excluded from the source ZIP.
