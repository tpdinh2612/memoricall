# Local M1 smoke handoff

**Run:** `m1v4smoke_1202b`  
**Final state:** interrupted safely; do not resume.

- The runner and its two API terminal sessions were sent Ctrl+C through their original execution sessions. All three sessions exited. No unrelated process was terminated.
- Preserved `reports/eval/m1v4smoke_1202b/manifest.json`, `journal.jsonl`, `dbs.json`, and `baseline_no_memory.raw.jsonl` unchanged.
- The journal's last durable event is `turn_started` for `baseline_no_memory / SAMPLE-03 / call_2 / turn 2`. Baseline had completed the preceding calls and turns recorded in the journal; Full had not begun. The current turn has no completed result and must be treated as unresolved.
- No final coverage/latency report exists for this run. No evaluation DB was reset or dropped. Do not resume because request side effects and client/server completion state require reconciliation.
- This run used `gpt-5-nano`; it is not evidence for the selected offline 8B model.

This handoff records execution state only. The original raw trace and journal remain the evidence artifacts.
