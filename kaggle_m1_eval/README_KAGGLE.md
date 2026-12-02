# MemoriCall offline M1 packaging

## Selected runtime model

Use **Qwen/Qwen3-8B**, pinned to revision `f10d685dfcbadf685d622d920b04637e9cb81dd8`, served by vLLM. The pinned configuration uses BF16, Qwen3 tool parsing, disabled reasoning mode, 8,192 token context and four local data-parallel replicas on L4 x4. Baseline and Full must use this exact same configuration. Qwen's model card documents its 8.2B size, 32K native context, multilingual instruction support and agent/tool use; vLLM documents the Qwen3 parser, Responses API, structured output and local data parallel flags. The target Kaggle image must still pass the local preflight before this is considered compatible.

## Files to upload

The current source ZIP and three notebooks are in this directory. Upload the ZIP and `source_manifest.json` as a private Kaggle Dataset named `memoricall-source`. The notebooks expect the prepared asset Dataset at `/kaggle/input/memoricall-offline-assets/`.

**Do not publish the frozen scenarios, source transcripts, split, CRM identities, or gold labels in the source ZIP.** The source manifest records their exclusion. The separate clean PostgreSQL business/RAG snapshot, scenario runtime input, and scoring-only gold package have not been exported or privacy-reviewed in this preparation. Until those three inputs exist and are attached with strict separation, the evaluation notebooks intentionally stop.

## Notebook sequence

1. Run `01_prepare_offline_assets.ipynb` on CPU with Internet ON. It verifies the source ZIP and downloads the pinned runtime and embedding snapshots and Linux wheels into `/kaggle/working/memoricall_offline_assets/`.
2. Validate the produced wheelhouse, model files and clean database asset archive, then publish them as a private Kaggle Dataset. Do not publish automatically.
3. Attach this dataset to `02_m1_baseline_eval.ipynb` and `03_m1_full_eval.ipynb`; select GPU L4 x4 and turn Internet OFF. Save Version / Save & Run All only after the target image preflight succeeds.
4. Baseline uses `baseline_no_memory`; Full uses `full`. They must restore separate equivalent clean DBs. Smoke state and official benchmark state must be separate.
5. Retrieve each arm's raw traces, annotation candidates, coverage, latency and DB evidence from `/kaggle/working/m1_baseline/` or `/kaggle/working/m1_full/` when implementation is complete. No output is uploaded from this local checkout.

## Current limitations

- The three notebooks are preparatory scaffolds and deliberately fail closed before database restore/evaluation. They are not yet runnable end-to-end.
- No portable PostgreSQL + pgvector business/RAG snapshot or identity-seed builder has been included. No PII or customer history was copied.
- Linux wheel ABI/CUDA closure and vLLM data-parallel startup are not verified on Kaggle.
- The offline local-vLLM runtime adapter is implemented but only local unit tests can be run here; no GPU/vLLM target acceptance was performed.
- Single-arm raw replay helper exists, but annotation review, gold isolation, protected exact-match scoring, and independent per-arm official scoring remain unresolved. The BTC scoring gate must remain authoritative.
- Kaggle execution, Save Version, model readiness, PostgreSQL restoration, official frozen replay and scoring have not been run.

## Provenance links

- [Qwen3-8B model card](https://huggingface.co/Qwen/Qwen3-8B)
- [vLLM OpenAI-compatible server](https://docs.vllm.ai/en/stable/serving/openai_compatible_server/)
- [vLLM Qwen3 parser](https://docs.vllm.ai/en/latest/api/vllm/parser/qwen3/)
- [vLLM data-parallel deployment](https://docs.vllm.ai/en/stable/serving/data_parallel_deployment/)
