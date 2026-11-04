"""Verify all development model-view evidence against the existing compiler.

Source verification is not claim entailment or an independent answer verdict.
"""

import argparse
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.contracts.knowledge import SafeEvidence  # noqa: E402
from src.rag.config import load_config  # noqa: E402
from src.rag.ingest import DryRun  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path)
    args = parser.parse_args()
    data = json.loads(args.development.read_text("utf-8"))
    manifest = json.loads((ROOT / "docs/rag/validation_manifest.json").read_text("utf-8"))
    dev_ids = set(manifest["development"])
    queries = {
        q["qid"]: q["question"]
        for q in json.loads((ROOT / "rag/qa_labeled.json").read_text("utf-8"))["questions"]
        if q["qid"] in dev_ids
    }
    compiler = DryRun(load_config())
    cache, rows = {}, []
    for trial in data["trials"]:
        assert {r["qid"] for r in trial["rows"]} == dev_ids and len(trial["rows"]) == 40
        for row in trial["rows"]:
            assert not row["operational_error"]
            for item in row["model_view"]["safe_evidence"]:
                evidence = SafeEvidence.model_validate(item)
                parent = evidence.chunk_id.split("#", 1)[0]
                if parent not in cache:
                    cache[parent] = compiler.demo(parent)["evidence"]
                assert item == next(e for e in cache[parent] if e["chunk_id"] == evidence.chunk_id)
            rows.append(
                {
                    "qid": row["qid"],
                    "mode": trial["mode"],
                    "query": queries[row["qid"]],
                    "decision": row["decision"],
                    "intent": row["intent"],
                    "evidence": row["evidence"],
                    "required_tools": row["required_tools"],
                    "required_claims": row["required_claims"],
                    "covered_claims": row["covered_claims"],
                    "coverage_failure": row["coverage_failure"],
                    "source_projection_matches": True,
                    "answer_verdict": "unreviewed_no_generated_answer",
                }
            )
    report = {
        "development_report": str(args.development),
        "validation_executed": 0,
        "reviewer": "Codex_source_revalidation_not_independent_human_review",
        "scope": "40_development_each_mode_source_and_output_only",
        "rows": rows,
        "freeze_ready": False,
    }
    path = ROOT / "artifacts/rag/continuation-20261104" / ("source-review-" + uuid4().hex + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", "utf-8")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
