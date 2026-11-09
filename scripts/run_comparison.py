"""Run paired configs and score the exact traces with BTC reference evaluator."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.reference_eval import evaluate, load_scenarios, load_trace, wer_cer
from scripts.run_eval import run
from src.agent.trace_schema import TraceConfig


def compare(
    scenarios: Path,
    out: Path,
    *,
    memory_backend: str = "postgres",
    mcp_catalog: bool = False,
    asr_dir: Path | None = None,
    run_id: str | None = None,
) -> dict:
    run_id = run_id or f"compare-{uuid4().hex[:12]}"
    out.parent.mkdir(parents=True, exist_ok=True)
    trace_dir = out.parent / (out.stem + "_traces")
    full_path, base_path = trace_dir / "full.jsonl", trace_dir / "baseline.jsonl"
    full_run = run(
        scenarios, TraceConfig.FULL, full_path,
        memory_backend=memory_backend, mcp_catalog=mcp_catalog, run_id=run_id,
    )
    base_run = run(
        scenarios, TraceConfig.BASELINE_NO_MEMORY, base_path,
        memory_backend=memory_backend, mcp_catalog=mcp_catalog, run_id=run_id,
    )
    if (
        full_run["n_turns"] != base_run["n_turns"]
        or full_run["input_sha256"] != base_run["input_sha256"]
    ):
        raise RuntimeError("Paired runs contain different inputs or turn counts")
    scenario_data = load_scenarios(str(scenarios))
    full = evaluate(scenario_data, load_trace(str(full_path)))
    baseline = evaluate(scenario_data, load_trace(str(base_path)))
    rq_f, rq_b = full["repeat_question_rate"]["value"], baseline["repeat_question_rate"]["value"]
    reduction = round((rq_b - rq_f) * 100 / rq_b, 1) if rq_b and rq_f is not None else None
    asr = wer_cer(str(asr_dir)) if asr_dir else None
    report = {
        "run_id": run_id, "n_scenarios": len(scenario_data),
        "scenario_ids": sorted(scenario_data),
        "n_turns_each": full_run["n_turns"], "memory_backend": memory_backend,
        "mcp_catalog": mcp_catalog,
        "input_sha256": full_run["input_sha256"],
        "traces": {"full": str(full_path), "baseline_no_memory": str(base_path)},
        "system": full, "baseline": baseline,
        "comparison": {
            "rqr_relative_reduction_pct": reduction,
            "same_scenarios_and_turns": True,
            "targets": {
                "rqr_relative_reduction_ge_40": {
                    "target": 40, "actual": reduction,
                    "status": "pending" if reduction is None else ("met" if reduction >= 40 else "missed"),
                },
                "tsr_ge_70": {
                    "target": 70, "actual": full["task_success_rate"]["value"],
                    "status": "pending" if full["task_success_rate"]["value"] is None else
                    ("met" if full["task_success_rate"]["value"] >= 70 else "missed"),
                },
                "price_hr_le_5": {
                    "target": 5,
                    "actual": full["hallucination_rate"]["price_promo_only"]["value"],
                    "status": "pending" if full["hallucination_rate"]["price_promo_only"]["value"] is None else
                    ("met" if full["hallucination_rate"]["price_promo_only"]["value"] <= 5 else "missed"),
                },
            },
        },
        "asr": asr if asr is not None else {"status": "pending", "reason": "No matched audio hypotheses"},
    }
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--memory-backend", choices=["postgres", "local"], default="postgres")
    parser.add_argument("--mcp-catalog", action="store_true")
    parser.add_argument("--asr", type=Path)
    parser.add_argument("--run-id")
    args = parser.parse_args()
    try:
        report = compare(
            args.scenarios, args.out, memory_backend=args.memory_backend,
            mcp_catalog=args.mcp_catalog, asr_dir=args.asr, run_id=args.run_id,
        )
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
    for label, data in (("baseline", report["baseline"]), ("full", report["system"])):
        print(
            label,
            "RQR", data["repeat_question_rate"]["value"],
            "CCR", data["context_carryover_rate"]["value"],
            "TSR", data["task_success_rate"]["value"],
            "price_HR", data["hallucination_rate"]["price_promo_only"]["value"],
        )
    print("RQR relative reduction", report["comparison"]["rqr_relative_reduction_pct"])
    print("Report", args.out)


if __name__ == "__main__":
    main()
