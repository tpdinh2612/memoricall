# M1 runner readiness — 28/11/2026

## Implemented and checked locally

- `eval.run_eval --dataset <directory>` reads any directory of BTC-style JSON scenarios. `--smoke` permits small public samples and never permits official scoring. Official runs require at least 20 regular plus 5 hard, reviewed labels, and an immutable scenario hash manifest. If the manifest points to the team Test split, its hash is checked.
- `eval.seed_identity --dataset <directory>` seeds only customer identities into a fresh eval DB. A scenario without `customer_id` gets a deterministic ID from its phone. It does not seed Dev history, Test transcripts, evaluator facts, or answers. `--smoke` permits public samples; official seeding requires reviewed files and a hash manifest.
- The runner requires two FastAPI instances with distinct database fingerprints, equal catalog/policy/model fingerprints, and zero prior calls, turns, imported customers, or Memory sessions at the start. It rejects `seed_history`; Memory develops through `/sessions/start`, `/turn/text`, and `/call/end` for each arm.
- Raw traces record inputs, outputs, tool mapping, MCP transport evidence, and available latency. A journal marks started/completed turns; uncertain outcomes require DB reconciliation before resume. `--export-reviewed` combines raw evidence with per-turn independent annotation and measured latency into schema-validated BTC TraceLog; it rejects missing labels, missing timing evidence, and overwrites.
- `scripts.validate_post_split` passed on 303 clean records: Dev 183/57 customers; Test 120/39 customers; no identity, phone, or dialogue overlap. Audio metadata matches 23 source transcripts, but listening has not verified speech content.

## Remaining gates

- No official M1 frozen set exists. The 25 Test-derived candidate scenarios contain customer turns and source IDs, but their persona, replay branches, `success_if`, `facts_established`, `must_carry_over`, `must_not_ask`, and claim gold require independent review. `eval.freeze_scenarios` currently exits 1 on an unreviewed candidate as intended.
- The live business tools and RAG use wall-clock dates. Historical Test calls cannot be scored against date-specific catalog, stock, or policy until the API/tool path accepts the scenario date. The runner blocks `--score-only` while that mismatch exists.
- Raw traces have no independently annotated questions, claims, or fact-use values; non-streaming paths lack measured TTFT. The export tool is ready, but BTC TraceLog scoring and latency acceptance remain blocked until reviewed annotation and timing evidence exist.
- PostgreSQL is reachable through the configured `.env`. An isolated Dev DB was created: Dev `--apply` imported 57 profiles, 183 episodes, 183 calls and 543 turns; a second apply added zero records. `scripts.check_dev_history` passed with no Test history and retrieved a real MCP Call Brief. Full and Baseline eval DBs had the same dense RAG/catalog snapshot and no preloaded turns before the smoke. The GPT-5 nano public smoke completed 2/2 turns per arm, but its raw trace is not official scoring.
- Test has 39 customer-disjoint groups, below the 40-scenario M2 minimum. Audio has 23 conversations / 15.15 minutes, below the 40 / 60-minute M1 gate; `asr/ground_truth.json` has 4 BTC dialogue labels but no paired files in `asr/audio/`.

## Local evidence

- `.venv\Scripts\python.exe -m scripts.validate_post_split`: exit 0; 183 Dev, 120 Test, 23 audio files, no validation errors. See `post_split_validation.json` and `.md`.
- `.venv\Scripts\python.exe -m scripts.ingest_history --input data/splits/dev.json --dry-run`: exit 0; 57 profiles, 183 episodes, 0 unverified persistent facts.
- `.venv\Scripts\python.exe -m eval.build_scenarios --input data/splits/test.json --level m1`: exit 0; 25 candidates including 5 hard.
- `.venv\Scripts\python.exe -m eval.freeze_scenarios`: exit 1, `Unreviewed scenario: M1-DRAFT-C002`; expected review gate.
- Targeted `pytest` on dataset/history/MCP/API/graph/trace export: 42 passed. These are local tests, not a PostgreSQL/provider benchmark.
- Real DB Dev ingestion and MCP Call Brief: `reports/eval/m1-prep-20261128-741dc306/` contains the apply, idempotency, and checker evidence; see `dbs.json` for owned DB names.
- `gpt-5-nano` Responses API probe returned HTTP 200; model selection tests passed (26 tests). The first persisted live turn recorded `model_provider=openai`, `model_id=gpt-5-nano`. A 120-second runner timeout left `public-smoke-gpt5nano-20261128-741dc306` needing reconciliation; the later smoke uses a fresh Baseline DB and a recorded 420-second request timeout.
- Paired smoke `public-smoke-gpt5nano-long-20261128-741dc306` exited 0: Baseline 2/2, Full 2/2 turns, no errors, `needs_annotation`. Full call 2 had a previous-call brief; Baseline did not. See `reports/eval/public-smoke-gpt5nano-long-20261128-741dc306/smoke_summary.md` for measured latency and limitations.

Next: review scenario gold, add scenario-date support, and validate BTC trace annotation before official evaluation. The smoke latency is far above the M1 targets and requires investigation on a larger representative sample.
