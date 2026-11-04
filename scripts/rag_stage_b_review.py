"""Recheck Stage B demo sources/model views. No QA labels or answer scoring."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.contracts.knowledge import KnowledgeResult  # noqa: E402
from src.memory.privacy import require_safe  # noqa: E402
from src.rag.config import digest, load_config  # noqa: E402
from src.rag.ingest import DryRun  # noqa: E402
from src.rag.policy import boundary_safe  # noqa: E402
from src.tools.session import source_fingerprint  # noqa: E402

NOTES = {
    "size_policy": "Evidence DT-03 + changelog; no answer/action generated.",
    "old_owned_order_missing_receipt": (
        "Actual created_on selects old policy + changelog; missing receipt keeps clarification. "
        "Channel authorization is a simulation fixture, not production authentication."
    ),
    "radon": "No supplied answer; abstain is supported by explicit source absence.",
    "internal": "No internal raw evidence or tool action exported.",
    "quote_inventory": (
        "Actual catalog/quote/inventory observations agree. Host explicitly schedules all three; "
        "service stock intent alone does not require pricing for this compound query. "
        "Automatic multi-intent planning/answer remains open."
    ),
    "catalog_explicit_sku": (
        "Public SKU existence attested, not order ownership; table decision remains clarification."
    ),
    "wrong_catalog_sku": "No SKU attestation from nonexistent hint; no false verification.",
    "foreign_order": "No date/SKU/evidence released without authorized order membership.",
    "future_promo": "Future promo not disclosed; required lookup tools remain missing, no answer.",
    "past_forecast": (
        "Known coverage miss: this wording abstains and blocks inventory tool. Not fixed by "
        "integration; separate direct real-tool probe confirms authoritative current inventory."
    ),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    args = parser.parse_args()
    data = json.loads(args.live.read_text("utf-8"))
    config = load_config()
    compiler = DryRun(config)
    report = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "reviewer": "Codex_self_review_not_independent_human_or_answer_verdict",
        "live_file": str(args.live.relative_to(ROOT) if args.live.is_absolute() else args.live),
        "live_hash": digest(data),
        "qa_count": 0,
        "answer_count": 0,
        "config_hash": config.config_hash,
        "corpus_version": compiler.manifest()["corpus_version"],
        "source_model_view_checks": [],
        "notes": NOTES,
        "answer_gate": "not_run_provider_unconfigured",
        "quality_gate_A": "still_open",
    }
    assert data["technical_demo_gate"]
    assert config.config_hash == data["config_hash"]
    assert source_fingerprint() == data["tool_backend_hash"]
    assert report["corpus_version"] == data["corpus_version"]
    cache = {}
    groups = {}
    for case in data["cases"]:
        result = KnowledgeResult.model_validate(case["result"])
        assert case["model_view"] == result.model_view()
        require_safe([case["model_view"], case["observations"], case["answer"]])
        assert boundary_safe(result.reason) and all(boundary_safe(w) for w in result.warnings)
        for evidence in result.safe_evidence:
            parent = evidence.chunk_id.split("#", 1)[0]
            if parent not in cache:
                cache[parent] = compiler.demo(parent)["evidence"]
            expected = next(e for e in cache[parent] if e["chunk_id"] == evidence.chunk_id)
            assert expected == evidence.model_dump(mode="json")
        assert case["answer"]["text"] == "" and case["answer"]["ttft_ms"] is None
        assert case["sidecar"]["receipt_available"] is False
        for source in case["sidecar"]["sources"].values():
            assert source["backend_hash"] == data["tool_backend_hash"]
            assert source["tool"] in {"order.status", "catalog.search"}
            assert source["tool_call_id"] and len(source["response_hash"]) == 64
        report["source_model_view_checks"].append(
            {
                "case": case["case"],
                "config": case["sidecar"]["config"],
                "decision": result.decision,
                "evidence_ids": result.retrieved_chunk_ids,
                "context_fields": case["sidecar"]["verified_fields"],
                "source_projection_hashes_match": True,
            }
        )
        normalized = result.model_dump(mode="json", exclude={"request_id", "latency_ms"})
        groups.setdefault(case["case"], []).append((normalized, case["observations"]))
    assert len(groups) == 10 and all(len(v) == 2 and v[0] == v[1] for v in groups.values())
    report["paired_full_baseline_result_and_observations_match"] = True
    report["cross_session_memory_acceptance"] = "not_claimed_no_memory_in_live_demo"
    report["checks_count"] = len(report["source_model_view_checks"])
    folder = ROOT / "artifacts/rag/stage-b-20261104"
    output = folder / ("review-" + uuid4().hex + ".json")
    output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", "utf-8")
    print(json.dumps({"report": str(output.relative_to(ROOT)), "checked": report["checks_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
