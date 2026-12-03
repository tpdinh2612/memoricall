# MemoriCall offline M1 packaging

## Selected runtime model

Use **Qwen/Qwen3-8B**, pinned to revision `f10d685dfcbadf685d622d920b04637e9cb81dd8`, served by vLLM. The pinned configuration uses BF16, Qwen3 tool parsing, disabled reasoning mode, 8,192 token context and four local data-parallel replicas on L4 x4. Baseline and Full must use this exact same configuration. Qwen's model card documents its 8.2B size, 32K native context, multilingual instruction support and agent/tool use; vLLM documents the Qwen3 parser, Responses API, structured output and local data parallel flags. The target Kaggle image must still pass the local preflight before this is considered compatible.

## Files to upload

The current source ZIP and three notebooks are in this directory. Upload the ZIP and `source_manifest.json` as a private Kaggle Dataset named `memoricall-source`. The two separated archives are under `datasets/`: `memoricall-eval-data.zip` and `memoricall-scoring-gold.zip`.

Keep all three datasets private. `memoricall-eval-data.zip` contains label-free replay inputs, identity seeds, and an allowlisted data-only business/RAG snapshot. The snapshot excludes customer identities and runtime state. `memoricall-scoring-gold.zip` contains the frozen scenario gold and review reports; attach it only in a separate scoring environment after replay and annotation. Never mount it in runtime or annotation notebooks. The source ZIP itself still excludes scenarios, Test split and gold.

## Notebook sequence

1. Run `01_prepare_offline_assets.ipynb` on CPU with Internet ON. Attach both `memoricall-source` and the private `memoricall-eval-data` dataset. The notebook verifies the source and runtime-data manifests, downloads pinned model and embedding snapshots, and prepares Linux wheels under `/kaggle/working/memoricall_offline_assets/`.
2. Validate the model files, wheelhouse, and database snapshot, then publish the prepared assets as a private Kaggle Dataset. Do not publish automatically.
3. Attach this dataset to `02_m1_baseline_eval.ipynb` and `03_m1_full_eval.ipynb`; select GPU L4 x4 and turn Internet OFF. Save Version / Save & Run All only after the target image preflight succeeds.
4. Baseline uses `baseline_no_memory`; Full uses `full`. They must restore separate equivalent clean DBs. Smoke state and official benchmark state must be separate.
5. Retrieve each arm's raw traces, annotation candidates, coverage, latency and DB evidence from `/kaggle/working/m1_baseline/` or `/kaggle/working/m1_full/` when implementation is complete. No output is uploaded from this local checkout.

## Current limitations

- The three notebooks are preparatory scaffolds and deliberately fail closed before database restore/evaluation. They are not yet runnable end-to-end.
- The database payload is a MemoriCall JSON data-only dump, not `pg_dump` custom format. It contains 10 allowlisted catalog/RAG tables (353 rows) and must be restored only after the packaged schema migrations. Restore has not yet been verified against the Kaggle PostgreSQL/pgvector image.
- `eval/kaggle_dataset_loader.py` verifies runtime manifests, rejects gold fields in runtime inputs, and implements a data-only restore helper. NB01 copies only `memoricall-eval-data`; no notebook loader opens the scoring archive. Identity seeds and customer dialogue remain in private datasets; do not publish these archives publicly.
- NB02/NB03 remain fail-closed scaffolds pending verified PostgreSQL bootstrap, identity seeding, and actual Kaggle image restore. They are not end-to-end runnable yet.
- Linux wheel ABI/CUDA closure and vLLM data-parallel startup are not verified on Kaggle.
- The offline local-vLLM runtime adapter is implemented but only local unit tests can be run here; no GPU/vLLM target acceptance was performed.
- Single-arm raw replay helper exists, but annotation review, gold isolation, protected exact-match scoring, and independent per-arm official scoring remain unresolved. The BTC scoring gate must remain authoritative.
- Kaggle execution, Save Version, model readiness, PostgreSQL restoration, official frozen replay and scoring have not been run.

## Provenance links

- [Qwen3-8B model card](https://huggingface.co/Qwen/Qwen3-8B)
- [vLLM OpenAI-compatible server](https://docs.vllm.ai/en/stable/serving/openai_compatible_server/)
- [vLLM Qwen3 parser](https://docs.vllm.ai/en/latest/api/vllm/parser/qwen3/)
- [vLLM data-parallel deployment](https://docs.vllm.ai/en/stable/serving/data_parallel_deployment/)
