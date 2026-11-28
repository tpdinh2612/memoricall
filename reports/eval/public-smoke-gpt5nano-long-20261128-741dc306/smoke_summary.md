# GPT-5 nano public smoke — 28/11/2026

Run `public-smoke-gpt5nano-long-20261128-741dc306` replayed a two-call, one-turn-per-call **unscored** public sample on separate PostgreSQL databases. Both API environments reported `openai/gpt-5-nano`, the same 136-SKU catalog and the same dense RAG corpus. Runner exit code: 0; manifest status: `needs_annotation`; completed 2/2 turns in each arm, with no runner errors. Request timeout was 420 seconds.

| Arm | Call | Call Brief (ms) | Chat TTFT (ms) | Chat total (ms) | Memory MCP events |
| --- | --- | ---: | ---: | ---: | ---: |
| Baseline no Memory | 1 | 1,027 | 192,695 | 197,658 | 0 |
| Baseline no Memory | 2 | 968 | 15,760 | 18,755 | 0 |
| Full | 1 | 2,287 | 23,178 | 24,613 | 2 |
| Full | 2 | 570 | 19,590 | 21,474 | 2 |

The second Full Call Brief has a prior-call summary and last-contact date; the second Baseline brief has neither. These are execution observations, not reviewed CCR/RQR/TSR/HR scores. All four TTFT/total values exceed the M1 p95 targets of 3,000/8,000 ms, but four turns are insufficient to estimate M1 p95. No audio or ASR was exercised. Historical scenario dates are not applied to business tools. The raw trace has no independent question, fact, or claim annotations; `score-only` remains blocked.

Evidence: `manifest.json`, `journal.jsonl`, `baseline_no_memory.raw.jsonl`, and `full.raw.jsonl` in this directory. The earlier run `public-smoke-gpt5nano-20261128-741dc306` timed out at 120 seconds after its first turn was committed; it is preserved separately with `needs_reconciliation` and was not resumed.
