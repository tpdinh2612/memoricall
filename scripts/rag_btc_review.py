"""Read-only BTC source comparison; synthetic evaluator probes, never QA/agent eval."""

import ast
import hashlib
import json
import runpy
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "eval/reference_eval.py"
NEW = ROOT / "data/btc/reference_eval (2).py"


def function_dumps(path):
    return {
        n.name: ast.dump(n, include_attributes=False)
        for n in ast.parse(path.read_text("utf-8")).body
        if isinstance(n, ast.FunctionDef)
    }


def probe():
    old, new = function_dumps(OLD), function_dumps(NEW)
    reference = runpy.run_path(str(NEW))
    # Minimal synthetic cases: not BTC development/validation or live tool calls.
    qa = {
        "questions": [
            {"qid": "synthetic_multi", "type": "multi_hop", "relevant_chunk_ids": ["A-01", "B-01"]},
            {"qid": "synthetic_missing", "type": "single", "relevant_chunk_ids": ["C-01"]},
        ]
    }
    fixture = {"qa": qa, "results": {"synthetic_multi": {"retrieved_chunk_ids": ["A-01"]}}}
    # In-memory synthetic files avoid changing source/QA or requiring temp ACLs.
    with patch("builtins.open", side_effect=lambda path, **kw: StringIO(json.dumps(fixture[path]))):
        missing = reference["rag_eval"]("qa", "results")
        fixture["results"]["synthetic_missing"] = {"retrieved_chunk_ids": []}
        explicit = reference["rag_eval"]("qa", "results")
    return {
        "source_sha256": {
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (OLD, NEW, ROOT / "data/btc/Q&A.md")
        },
        "changed_functions": sorted(k for k in new if old.get(k) != new[k]),
        "rag_eval_ast_unchanged": old["rag_eval"] == new["rag_eval"],
        "synthetic_only": True,
        "validation_executed": 0,
        "probes": {
            "one_of_two_relevant_is_btc_any_hit": missing["recall@5"],
            "one_of_two_is_not_full_multihop": missing["multi_hop_full_recall@5"],
            "explicit_empty_retains_failure": explicit["recall@5"],
            "created_order_alias": reference["args_match"](
                {"order_id": "OD682761"}, {"order_id": "OD600001"}, {"OD600001"}
            ),
            "wrong_order_not_alias": reference["args_match"](
                {"order_id": "OD682761"}, {"order_id": "OD600099"}, {"OD600001"}
            ),
        },
        "decisions": {
            "cod_exact_boundary": (
                "scoring dispute closed by Q&A question 9; reference tool is transaction authority"
            ),
            "receipt_date": "not supplied; no invented received_on",
            "q57": "not addressed; original labels unchanged",
            "q43": "not addressed; original labels unchanged",
            "tool_trace": "retain real order.create result in R7; no agent change in R0-R5",
        },
    }


def main():
    report = probe()
    output = ROOT / "artifacts/rag/btc-review-20261103" / ("reference-" + uuid4().hex + ".json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
