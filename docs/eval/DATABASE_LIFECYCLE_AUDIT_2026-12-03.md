# Evaluation Database Lifecycle Audit and Cleanup Proposal

**Audit date:** 2026-12-03 (Asia/Saigon)  
**Scope:** Local PostgreSQL inventory, evaluation database creation/replay paths, and cleanup safeguards.  
**Change status:** Historical audit plus authorized implementation results. The separately pasted cleanup task explicitly authorized removal of the 17 listed databases; no evaluation report, trace, or manifest was removed.

## Findings

### Live inventory

Read-only inventory through the local PostgreSQL `postgres` database found 24 databases total: 22 non-template databases and the two PostgreSQL templates. This agrees with the reported inventory. At query time, all evaluation databases had zero active and total sessions; the `postgres` database had two active and three total sessions. Database sizes below are point-in-time `pg_database_size` readings.

| Class | Count | Approx. storage | Current disposition |
|---|---:|---:|---|
| Protected application/evaluation/system databases (non-template) | 5 | Not summed here | Never cleanup targets |
| Temporary evaluation arm databases | 16 | 154.7 MiB | Candidate class, but individual runs need artifact/status review |
| Historical seed database | 1 | 9.6 MiB | Preserve pending verified snapshot restore |
| PostgreSQL templates | 2 | Not summed here | System databases; never cleanup targets |

The 16 temporary databases are:

| Database | Size | Run |
|---|---:|---|
| `btc_m1_base_m1v2smoke_1202b` | 9.62 MiB | `m1v2smoke_1202b` |
| `btc_m1_full_m1v2smoke_1202b` | 9.59 MiB | `m1v2smoke_1202b` |
| `btc_m1_base_m1v2smoke_1202c` | 9.67 MiB | `m1v2smoke_1202c` |
| `btc_m1_full_m1v2smoke_1202c` | 9.64 MiB | `m1v2smoke_1202c` |
| `btc_m1_base_m1v2smoke_1202d` | 9.67 MiB | `m1v2smoke_1202d` |
| `btc_m1_full_m1v2smoke_1202d` | 9.64 MiB | `m1v2smoke_1202d` |
| `btc_m1_base_m1v2smoke_1202e` | 9.67 MiB | `m1v2smoke_1202e` |
| `btc_m1_full_m1v2smoke_1202e` | 9.64 MiB | `m1v2smoke_1202e` |
| `btc_m1_base_m1v4int_1202a` | 9.67 MiB | `m1v4int_1202a` |
| `btc_m1_full_m1v4int_1202a` | 9.64 MiB | `m1v4int_1202a` |
| `btc_m1_base_m1v4int_1202b` | 9.69 MiB | `m1v4int_1202b` |
| `btc_m1_full_m1v4int_1202b` | 9.79 MiB | `m1v4int_1202b` |
| `btc_m1_base_m1v4smoke_1202a` | 9.73 MiB | `m1v4smoke_1202a` |
| `btc_m1_full_m1v4smoke_1202a` | 9.64 MiB | `m1v4smoke_1202a` |
| `btc_m1_base_m1v4smoke_1202b` | 9.77 MiB | `m1v4smoke_1202b` |
| `btc_m1_full_m1v4smoke_1202b` | 9.64 MiB | `m1v4smoke_1202b` |

The seed is `btc_m1_seed_m1v2smoke_1202b` (9.64 MiB). Its `rag_snapshot_manifest.json` reports `copied_and_verified`, and paired arm databases were cloned from it. That is not sufficient evidence that a seed backup/snapshot was independently restored and checked in a separate test database. Keep the seed protected until such a restore check is recorded.

Protected database names are `btc_m1_dev_741dc306`, `telesale_eval_baseline`, `telesale_eval_full`, `telesale_memory`, `postgres`, `template0`, and `template1`. In this inventory, the five first entries were present as non-template databases; `template0` and `template1` were the template databases.

### Why temporary databases remain

- `eval.prepare_text_eval`, `eval.prepare_quick_text_eval`, and `eval.clone_eval_arms` create run-specific databases and write a `reports/eval/<run-id>/dbs.json` ownership map.
- `eval.run_text_paired` and `eval.run_single_arm` write raw traces and manifests, but do not call a teardown utility. `run_text_paired` records `complete` or `partial` then exits; `run_single_arm` records `needs_annotation` or `needs_reconciliation`. Neither owns nor removes its databases.
- Preparation failures after the seed or one arm is created can leave partial databases behind. There is no central registry/state machine to distinguish an owned database from an unrelated one, and no cleanup on successful completion.
- Probe scripts demonstrate `try/finally` deletion for databases they create themselves, but each has its own name checks and direct `DROP DATABASE` code. This pattern does not manage evaluation run artifacts and is not a shared lifecycle utility.
- Run artifacts are stored separately under `reports/eval`; dropping a DB without validating and exporting those artifacts could lose the only useful record of an evaluation state.

### Artifact and run-state review

Available manifests show `m1v2smoke_1202b` through `m1v2smoke_1202e` as `needs_reconciliation` with zero completed turns. `m1v4smoke_1202a` is `needs_reconciliation` with baseline turns recorded and no full-arm turns. `m1v4smoke_1202b` remains marked `running` in its manifest. The two `m1v4int` runs have database ownership manifests but no paired completion manifest found. These states are unresolved and should be retained for debugging until reconciled or explicitly designated failed and aged out.

The readiness report dated 2026-12-02 says no new clone or runtime evaluation was started in that attempt. It does not certify the earlier run artifacts as exported or reconciled.

## Proposed lifecycle design

Reuse the existing psycopg setup patterns, `.env`/`DATABASE_URL` endpoint handling, and the `dbs.json` ownership manifest. Add one shared utility (suggested `eval/database_lifecycle.py`) and have preparation and evaluation runners call it.

1. **Inventory:** Report database name, size, template/connection flags, class, active/total sessions, owner run ID, artifact status, creation/last-seen metadata when available. Use PostgreSQL catalog queries; do not expose DSNs or credentials.
2. **Classification:** Exact protected-name denylist first; known historical seed prefix as `seed`; run-owned names recorded in a valid `dbs.json` as `temporary`; known canonical names as `permanent`; unknown names as `unclassified` and never cleanup-eligible. Avoid prefix-only deletion authority.
3. **Ownership and timestamps:** Write a lifecycle manifest atomically at creation with run ID, exact database names, purpose, creation time, and state. Record terminal state and failure details without overwriting raw run evidence. A DB missing its ownership manifest is not eligible for automatic cleanup.
4. **Artifact export gate:** Before cleanup, require a terminal run state and a complete artifact manifest listing expected files and SHA-256 hashes (including raw arm traces, progress/journal, final run manifest, and coverage). Recompute hashes and confirm paths stay inside that run’s artifact directory. Missing, partial, or mismatched export evidence blocks cleanup.
5. **Connection check:** Refuse cleanup when any target has sessions. Do not terminate sessions automatically; report PIDs/counts and let the operator close the run cleanly.
6. **Dry-run default and explicit confirmation:** Inventory and cleanup planning are read-only by default. A destructive invocation must require an explicit `--apply` and an exact typed confirmation string containing the run ID; show exact database names and expected reclaimed size before confirmation. Re-query protections, ownership, age, artifact hashes, and connections immediately before each drop.
7. **Automatic success cleanup:** After a successful paired evaluation, finish and validate artifact export first, then run the same guarded deletion routine for temporary arm databases. Keep the seed outside this success cleanup path.
8. **Failed-run retention:** Keep failed, partial, interrupted, or unreconciled databases by default for debugging. Permit cleanup only after an operator explicitly classifies a run as failed/abandoned, export verification passes, and configured retention age has elapsed.
9. **Retention configuration:** Add a documented `EVAL_TEMP_DB_RETENTION_DAYS` setting (proposed default: 14 days). The age applies only to run-owned temporary databases with verified exports and terminal status. Seed databases have a separate indefinite hold until snapshot restore verification is recorded.
10. **Audit trail:** Record each cleanup plan and result in a JSONL lifecycle log with actor/time, selected run, names, artifact hashes, active-session check, confirmation, and database-drop result. Never log connection strings.

### Approval boundary for existing databases

This proposal does not authorize deletion of any current database. Once approved and implemented, the initial cleanup should still be a separate dry-run review. Existing incomplete runs should remain retained until their reports are reconciled and their artifacts are explicitly verified. The seed should remain protected until a documented restore into a separate test database passes integrity checks.

## Suggested implementation and verification sequence

1. Implement the shared lifecycle helper, runner hooks, safety tests, and README lifecycle section.
2. Test only pure safety decisions and mocked PostgreSQL calls; ensure dry-run is the default and protected/unowned/connected/unexported databases can never be dropped.
3. Run inventory and dry-run against the existing server and inspect the exact proposed target list.
4. Separately confirm seed snapshot restore verification and reconcile/export the historical run artifacts.
5. Request approval of a specific cleanup plan; only then run the explicit destructive command.

## Evidence limits

The initial inventory is a point-in-time local PostgreSQL observation. Database sizes are approximate and may change. Active connection counts were read from `pg_stat_activity`; they do not prove an application process will not reconnect. The separate historical-seed archive restore and runtime verification results are recorded below.

## Authorized follow-up results

### Historical database cleanup

Before deletion, the seed was exported using PostgreSQL 17 `pg_dump` custom format to:

`artifacts/db_snapshots/btc_m1_seed_m1v2smoke_1202b_20261203.dump`

Archive size is 341,708 bytes. SHA-256 is
`14edf77f2c5e99bd69ad2776225b294296282fd6ee1244f163eddb288d7c26f1`.
`pg_restore --list` succeeded. The archive was restored into a separate temporary
verification database; row-and-column fingerprints matched across all 31
application tables and 385 rows, with `vector 0.8.7` present. That temporary
verification database was removed after the comparison. The verification record
is `artifacts/db_snapshots/btc_m1_seed_m1v2smoke_1202b_20261203.manifest.json`.

Immediately before cleanup, the full inventory exactly matched the audited 24
names, the 17 deletion targets had no connections, and process inspection found
only DEV API/Streamlit and MCP processes; no evaluation runner or baseline/full
API listener was active. The exact 16 temporary arm names and historical seed
listed above were dropped individually without terminating sessions. No unknown
database was found or removed. Final inventory is exactly:

- `btc_m1_dev_741dc306`
- `telesale_eval_baseline`
- `telesale_eval_full`
- `telesale_memory`
- `postgres`
- `template0`
- `template1`

Existing `reports/eval/` artifacts, traces, manifests, and reports were preserved.

### Four remaining database checks

All four configured DSNs connected to their intended database. Current additive
migrations were applied through migration 0009. Each database has pgvector 0.8.7,
five catalog sources, 136 products, and the active corpus has 14 policy documents,
97 chunks, and 97 embeddings in a 384-dimensional space. Baseline and Full have
identical product/source and complete dense-RAG fingerprints; both had zero calls,
turns, orders, profile facts, working state, and episodes at the end of checks.

The embedding metadata identifies `intfloat/multilingual-e5-small`, revision
`614241f622f53c4eeff9890bdc4f31cfecc418b3`, dimension 384, and the same
`space_id` across all four databases. A direct pgvector cosine query returned five
finite ranked rows per database. A model-backed `DenseRetriever` probe was started
but did not finish model loading in the local process window, so model encoding
and end-to-end text retrieval are not claimed as verified.

DEV initially had no active RAG snapshot. The existing `eval.copy_rag_snapshot`
utility copied the verified Baseline snapshot into the empty RAG tables in DEV;
readback matched the source fingerprint. DEV call/turn history and customer
Memory were left intact (183 calls, 543 turns, 183 episodic sessions at audit
time). LIVE retained its pre-existing 335 calls, 946 turns, 447 sessions, 89
facts, 54 working states, and 447 episodes. LIVE’s five source checksums match
the evaluation snapshot, but its 136 product rows have a different fingerprint.
That data was preserved; no live catalog or Memory rows were replaced.

### Runtime isolation changes

Added `scripts/launch_agent.py` and `src/agent/runtime_profile.py` for DEV,
Baseline, Full, and LIVE. Each profile validates all four assigned DSNs, rejects
misrouting and duplicate targets, checks database identity, then sets process-local
`DATABASE_URL`, `RAG_DATABASE_URL`, and `M1_EVAL_MODE` before importing FastAPI.
Default API ports are 8001, 8002, 8003, and 8004. LIVE Streamlit now launches via
`scripts/launch_streamlit.py --profile live` and targets 8004; DEV remains
available at 8001. The UI shows its environment and profile-locked modes are
rejected by the API.

Paired and single-arm local replay now require the canonical evaluation database
and matching Baseline/Full runtime profile. `eval.prepare_canonical_eval` verifies
equivalent catalog and dense-RAG state and defaults to dry-run. Its explicit
`--apply --confirm RESET-CANONICAL-EVAL` path clears only evaluation runtime
history tables after checking the exact seven-database inventory and zero active
connections; it does not reset LIVE. The README documents the launch and reset
sequence. Kaggle database/package workflow was not changed.

### Verification performed

- Seed custom archive listed, restored, and compared successfully; archive digest recorded.
- Four DSN/profile resolutions returned the expected database name and port.
- Authenticated API startup probes passed for Baseline, Full, and LIVE on temporary ports; each reported its intended database and evaluation mode. Wrong memory-mode requests returned HTTP 400. Those temporary API processes were stopped afterward.
- `eval.prepare_canonical_eval` dry-run passed with equivalent arms and clean runtime state.
- Focused tests: `tests/test_runtime_profile.py` and `tests/test_m1_eval_routing.py`: **24 passed**.
- Model-backed embedding loading did not finish, as noted above. No customer prompt or external model/provider request was made.
