"""Compare two real development trials; no runtime labels or validation use."""

import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def compare(before, after):
    assert before["validation_executed"] == after["validation_executed"] == 0
    assert before["qa_source_sha256"] == after["qa_source_sha256"]
    comparisons = []
    after_modes = {t["mode"]: t for t in after["trials"]}
    for old in before["trials"]:
        new = after_modes[old["mode"]]
        assert old["mode"] == new["mode"]
        assert old["input_set_hash"] == new["input_set_hash"]
        assert old["manifest"]["source_files"] == new["manifest"]["source_files"]
        a = {r["qid"]: r for r in old["rows"]}
        b = {r["qid"]: r for r in new["rows"]}
        assert a.keys() == b.keys() and len(a) == 40
        for qid in a:
            assert a[qid]["request_context_hash"] == b[qid]["request_context_hash"]
        comparisons.append(
            {
                "mode": old["mode"],
                "before_corpus": old["ingest"]["corpus_version"],
                "after_corpus": new["ingest"]["corpus_version"],
                "ranking_unchanged": all(a[q]["ranked"] == b[q]["ranked"] for q in a),
                "matched_request_contexts": True,
                "matched_source_and_embedding_inputs": True,
                "source_match_scope": "policy_Markdown_and_embedding_inputs",
                "auxiliary_sources_before": old["manifest"].get("auxiliary_sources", {}),
                "auxiliary_sources_after": new["manifest"].get("auxiliary_sources", {}),
                "auxiliary_sources_unchanged": old["manifest"].get("auxiliary_sources", {})
                == new["manifest"].get("auxiliary_sources", {}),
                "ranking_before": old["ranking_metrics"],
                "ranking_after": new["ranking_metrics"],
                "evidence_before": old["evidence_metrics"],
                "evidence_after": new["evidence_metrics"],
                "decisions_before": old["decision_counts"],
                "decisions_after": new["decision_counts"],
                "operational_errors": new["operational_errors"],
                "changes": [
                    {
                        "qid": q,
                        "before": {
                            k: a[q].get(k)
                            for k in ("decision", "evidence", "intent", "coverage_failure")
                        },
                        "after": {
                            k: b[q].get(k)
                            for k in ("decision", "evidence", "intent", "coverage_failure")
                        },
                    }
                    for q in a
                    if any(
                        a[q].get(k) != b[q].get(k)
                        for k in ("decision", "evidence", "intent", "coverage_failure")
                    )
                ],
            }
        )
    return {
        "stage": "A",
        "validation_executed": 0,
        "trials": comparisons,
        "answer_generated": False,
        "review_status": "metric comparison; semantic decisions require source review",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    args = parser.parse_args()
    report = compare(
        json.loads(args.before.read_text("utf-8")), json.loads(args.after.read_text("utf-8"))
    )
    report["reports"] = {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (args.before, args.after)
    }
    output = ROOT / "artifacts/rag/stage-a-20261104" / ("comparison-" + uuid4().hex + ".json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
