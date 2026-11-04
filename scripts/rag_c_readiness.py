"""Development-only readiness screen, no QA execution or validation access."""

import argparse
import json
import tomllib
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def assess(report, dev_ids, targets):
    if report["validation_executed"] != 0:
        raise ValueError("NOT_A_DEVELOPMENT_ONLY_REPORT")
    screens = []
    for trial in report["trials"]:
        ids = [r["qid"] for r in trial["rows"]]
        if len(ids) != len(dev_ids) or set(ids) != set(dev_ids):
            raise ValueError("MISSING_DUPLICATE_OR_UNKNOWN_DEVELOPMENT_ID")
        metrics = trial["ranking_metrics"]
        checks = {
            "recall3": metrics["recall_at_3"] >= targets["recall_at_3_min"],
            "recall5": metrics["recall_at_5"] >= targets["recall_at_5_min"],
            "multi_hop": metrics["multi_hop_full_at_5"]
            >= targets["multi_hop_full_recall_at_5_min"],
            "no_operational_errors": not any(r["operational_error"] for r in trial["rows"]),
            "warm_latency": trial["warm_p95_ms"] <= targets["retrieval_warm_p95_ms_max"],
        }
        screens.append(
            {
                "mode": trial["mode"],
                "config_hash": trial["config_hash"],
                "corpus_version": trial["ingest"]["corpus_version"],
                "development_target_screen": checks,
                "ranking_metrics": metrics,
                "evidence_metrics": trial["evidence_metrics"],
                "decision_counts": trial["decision_counts"],
            }
        )
    return {
        "scope": "development_only_not_R6_acceptance",
        "validation_executed": 0,
        "screens": screens,
        "answer_review": "not_run_no_provider",
        "review_kind": "automated_metric_screen_not_semantic_verdict",
        "gates": {
            "freeze_C": False,
            "source_context_protocol": "conditional_missing_receipt",
            "semantic_claim_review": "open",
            "production_authorization": "open",
            "answer_provider": "open",
            "agent": "open",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path)
    args = parser.parse_args()
    report = json.loads(args.development.read_text("utf-8"))
    manifest = json.loads((ROOT / "docs/rag/validation_manifest.json").read_text("utf-8"))
    targets = tomllib.loads((ROOT / "docs/rag/acceptance.toml").read_text("utf-8"))
    result = assess(report, manifest["development"], targets)
    result["development_report"] = str(args.development)
    path = ROOT / "artifacts/rag/continuation-20261104" / ("readiness-" + uuid4().hex + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=True, indent=2) + "\n", "utf-8")
    print(path.relative_to(ROOT))
    return 0  # Successful report collection, NOT permission to execute validation.


if __name__ == "__main__":
    raise SystemExit(main())
