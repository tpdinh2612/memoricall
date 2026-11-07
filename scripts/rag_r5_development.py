"""Development-only live ablation. Labels stay here, never in the service.

Creates immutable corpora with the existing compiler, retains dense as active
after the final trial. No validation execution, responder, business tool or ANN.
"""

import argparse
import json
import math
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402

from scripts.rag_r2_demo import memory_fingerprint  # noqa: E402
from src.contracts.knowledge import KnowledgeRequest  # noqa: E402
from src.rag.config import RagConfig, digest, load_config  # noqa: E402
from src.rag.embeddings import LocalEmbedder  # noqa: E402
from src.rag.ingest import DryRun  # noqa: E402
from src.rag.preflight import database_check, hardware_check  # noqa: E402
from src.rag.repository import RagRepository, database_url  # noqa: E402
from src.rag.service import KnowledgeService  # noqa: E402


def unique_parents(ranking):
    return list(dict.fromkeys(x["parent_chunk_id"] for x in ranking))


def rrf_rankings(dense, lexical, *, k, lexical_weight):
    """Evaluator-only rank fusion. No raw score addition or runtime label input."""
    scores = {}
    for ranked, weight in ((dense, 1.0), (lexical, lexical_weight)):
        for rank, parent in enumerate(dict.fromkeys(ranked), 1):
            scores[parent] = scores.get(parent, 0.0) + weight / (k + rank)
    return sorted(scores, key=lambda parent: (-scores[parent], parent))


def metrics(rows, field):
    labelled = [r for r in rows if r["relevant"]]
    multi = [r for r in labelled if r["type"] == "multi_hop"]
    return {
        "denominator": len(labelled),
        "multi_hop_denominator": len(multi),
        **{
            f"recall_at_{k}": sum(
                len(set(r[field][:k]) & set(r["relevant"])) / len(r["relevant"]) for r in labelled
            )
            / len(labelled)
            for k in (3, 5)
        },
        **{
            f"btc_any_hit_at_{k}": sum(
                bool(set(r[field][:k]) & set(r["relevant"])) for r in labelled
            )
            / len(labelled)
            for k in (3, 5)
        },
        "multi_hop_full_at_5": sum(set(r["relevant"]) <= set(r[field][:5]) for r in multi)
        / len(multi),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--hybrid-trial", action="store_true", help="Explicit live RRF trial; retain dense default"
    )
    args = parser.parse_args()
    config = load_config()
    manifest = json.loads((ROOT / "docs/rag/validation_manifest.json").read_text("utf-8"))
    source = (ROOT / "rag/qa_labeled.json").read_bytes()
    import hashlib

    assert hashlib.sha256(source).hexdigest() == manifest["source_sha256"]
    development = set(manifest["development"])
    assert len(development) == 40 and not development & set(manifest["validation"])
    # Read the labelled file only in this evaluator; select development before
    # executing requests or inspecting labels. No expected_answer is used.
    questions = [q for q in json.loads(source)["questions"] if q["qid"] in development]
    assert {q["qid"] for q in questions} == development and len(questions) == 40
    output = ROOT / "artifacts/rag/r5-20261103" / ("development-" + uuid4().hex + ".json")
    output.parent.mkdir(parents=True, exist_ok=True)
    dsn = database_url(config)
    report = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "stage": "R5",
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "hardware": hardware_check(),
        "database_read_only_precheck": database_check(config),
        "qa_source_sha256": manifest["source_sha256"],
        "development_count": 40,
        "validation_executed": 0,
        "answer_generated": False,
        "agent_used": False,
        "context": {
            "call_date": "2026-10-15",
            "source": "catalog/products.json.reference_date",
            "order_and_receipt_dates": "not inferred; no trusted delivery source",
            "sku_refs": "empty; no gold annotation supplied",
        },
        "metric_definitions": {
            "recall_at_k": "macro fraction of relevant unique parents; unchanged internal target",
            "btc_any_hit_at_k": "BTC rag_eval recall@k; any relevant unique parent hit",
            "missing": "retained in denominator; operational error is not a correct refusal",
        },
        "trials": [],
    }
    if report["database_read_only_precheck"]["status"] != "ok":
        report["status"] = "operational_error_before_trials"
        report["executed_development_requests"] = 0
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(str(output.relative_to(ROOT)))
        return 2
    report["memory_before"] = memory_fingerprint(dsn)

    def save():
        report["executed_development_requests"] = sum(len(t["rows"]) for t in report["trials"])
        output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")

    def make_request(query):
        return KnowledgeRequest(
            knowledge_schema_version="knowledge/1.0",
            request_id=uuid4().hex,
            query_redacted=query,
            call_date=date(2026, 10, 15),
        )

    embedder = LocalEmbedder(config)
    input_identity = None
    for mode in ("bm25", "dense", "hybrid_rrf") if args.hybrid_trial else ("bm25", "dense"):
        raw = config.model_dump()
        raw["service"]["mode"] = mode
        raw["retrieval"]["hybrid"] = mode == "hybrid_rrf"
        trial_config = RagConfig.model_validate(raw)
        run = DryRun(trial_config)
        inputs = {c.chunk_id: c.content_hash for c in run.chunks}
        if input_identity is not None:
            assert inputs == input_identity
        input_identity = inputs
        repo = RagRepository(dsn, trial_config)
        ingest = repo.ingest(run, embedder=embedder)
        trial = {
            "mode": mode,
            "config": trial_config.model_dump(),
            "config_hash": trial_config.config_hash,
            "ingest": ingest,
            "manifest": run.manifest(),
            "input_set_hash": digest(inputs),
            "rows": [],
            "warmup": [],
        }
        report["trials"].append(trial)
        with KnowledgeService(trial_config, dsn=dsn) as service:
            for _ in range(3):
                result = service.search(make_request("Chính sách đổi size lần đầu có phí không?"))
                trial["warmup"].append(
                    {
                        "latency_ms": result.latency_ms,
                        "decision": result.decision,
                        "warnings": result.warnings,
                        "error_code": service.last_trace.get("error_code"),
                    }
                )
                save()
                assert "OPERATIONAL_ERROR" not in result.warnings
            for q in questions:
                row = {
                    "qid": q["qid"],
                    "type": q["type"],
                    "relevant": q["relevant_chunk_ids"],
                    "ranked": [],
                    "evidence": [],
                    "operational_error": False,
                }
                try:
                    req = make_request(q["question"])
                    row["request_context_hash"] = digest(
                        req.model_dump(mode="json", exclude={"request_id"})
                    )
                    result = service.search(req)
                    row.update(
                        decision=result.decision,
                        warnings=result.warnings,
                        latency_ms=result.latency_ms,
                        required_tools=result.required_tools,
                        ranked=unique_parents(service.last_trace.get("ranking", [])),
                        evidence=list(
                            dict.fromkeys(e.chunk_id.split("#", 1)[0] for e in result.safe_evidence)
                        ),
                        operational_error="OPERATIONAL_ERROR" in result.warnings,
                        intent=service.last_trace.get("intent"),
                        required_claims=service.last_trace.get("required_claims", []),
                        covered_claims=service.last_trace.get("covered_claims", []),
                        coverage_failure=service.last_trace.get("coverage_failure"),
                        evidence_role=service.last_trace.get("evidence_role", "policy_evidence"),
                        evidence_complete=service.last_trace.get("evidence_complete", False),
                        guidance_complete=service.last_trace.get("guidance_complete"),
                        all_query_claims_proven=service.last_trace.get("all_query_claims_proven"),
                        recommendation_witnesses=service.last_trace.get(
                            "recommendation_witnesses", []
                        ),
                        product_context_witnesses=service.last_trace.get(
                            "product_context_witnesses", []
                        ),
                        product_subjects=service.last_trace.get("product_subjects", []),
                        product_context_partial=service.last_trace.get("product_context_partial"),
                        model_view=result.model_view(),
                        component_rankings=service.last_trace.get("component_rankings", {}),
                        rrf=service.last_trace.get("rrf"),
                        decision_review="unreviewed; evidence output is not a generated answer",
                    )
                    row["rss_bytes"] = sum(
                        p.memory_info().rss
                        for p in [
                            psutil.Process(os.getpid()),
                            *psutil.Process(os.getpid()).children(recursive=True),
                        ]
                        if p.is_running()
                    )
                except Exception:
                    row.update(operational_error=True, error="REQUEST_OR_SERVICE_ERROR")
                trial["rows"].append(row)
                save()
        trial["ranking_metrics"] = metrics(trial["rows"], "ranked")
        trial["evidence_metrics"] = metrics(trial["rows"], "evidence")
        times = sorted(r["latency_ms"] for r in trial["rows"] if "latency_ms" in r)
        trial["warm_p95_ms"] = times[math.ceil(0.95 * len(times)) - 1] if times else None
        trial["operational_errors"] = sum(r["operational_error"] for r in trial["rows"])
        trial["decision_counts"] = {
            d: sum(r.get("decision") == d for r in trial["rows"])
            for d in ("answerable", "abstain", "needs_clarification", "handoff_required")
        }
        save()
    # Exploratory fusion of real rankings only, explicitly NOT a deployed hybrid
    # service. It cannot establish policy safety, latency or service readiness.
    maps = [{r["qid"]: r for r in t["rows"]} for t in report["trials"][:2]]
    report["matched_request_contexts"] = all(
        maps[0][q].get("request_context_hash") == maps[1][q].get("request_context_hash")
        and maps[0][q].get("request_context_hash") is not None
        for q in development
    )
    report["matched_source_sets"] = (
        report["trials"][0]["manifest"]["source_files"]
        == report["trials"][1]["manifest"]["source_files"]
    )
    assert report["matched_request_contexts"] and report["matched_source_sets"]
    fused = []
    for qid in sorted(development):
        score = {}
        for mapping in maps:
            for rank, parent in enumerate(mapping[qid]["ranked"], 1):
                score[parent] = score.get(parent, 0.0) + 1 / (60 + rank)
        fused.append({**maps[0][qid], "ranked": sorted(score, key=lambda p: (-score[p], p))})
    report["rrf_exploratory"] = {
        "k": 60,
        "ranking_metrics": metrics(fused, "ranked"),
        "service_measured": False,
        "enabled": False,
        "reason": "offline rank fusion; no hybrid policy/latency acceptance",
    }
    report["weighted_rrf_exploratory"] = []
    # Fixed small development grid: equal RRF lost multi-hop in the previous
    # trial, so test whether reducing lexical influence preserves dense recall.
    # These are replays of real rankings, not live service/hybrid measurements.
    for k in (10, 30, 60):
        for weight in (0.25, 0.5, 1.0):
            rows = [
                {
                    **maps[1][qid],
                    "ranked": rrf_rankings(
                        maps[1][qid]["ranked"],
                        maps[0][qid]["ranked"],
                        k=k,
                        lexical_weight=weight,
                    ),
                }
                for qid in sorted(development)
            ]
            report["weighted_rrf_exploratory"].append(
                {
                    "k": k,
                    "dense_weight": 1.0,
                    "lexical_weight": weight,
                    "ranking_metrics": metrics(rows, "ranked"),
                    "service_measured": False,
                }
            )
    report["optional"] = {
        "fuzzy": "not_run: no separate ASR/typo evidence",
        "reranker": "not_run: service coverage/provenance unresolved; no justified model load",
        "ann": "off: exact search over 97 vectors",
    }
    report["memory_unchanged"] = memory_fingerprint(dsn) == report["memory_before"]
    report["best_measured_ranking"] = max(
        report["trials"], key=lambda t: t["ranking_metrics"]["recall_at_5"]
    )["mode"]
    report["production_selection"] = "retain dense baseline; full service quality not established"
    report["r4_gate"] = "open: coverage, provenance and source disputes"
    report["r5_gate"] = "partial: measured development; quality/context gates remain open"
    if args.hybrid_trial:
        report["hybrid_hypothesis"] = (
            "Dense and BM25 have complementary dev misses; prior k30 lexical_weight0.5 replay "
            "improved Recall5. Test unchanged policy on live RRF with both original audits."
        )
        # Full config is corpus identity, so restore via compiler/repository, not
        # by using hybrid vectors under a dense version or editing the pointer.
        report["restored_default"] = RagRepository(dsn, config).ingest(
            DryRun(config), embedder=embedder
        )
    report["validation_and_r6_r8"] = "not_run"
    save()
    print(
        json.dumps(
            {
                "report": str(output.relative_to(ROOT)),
                "baselines": [
                    {
                        k: t[k]
                        for k in (
                            "mode",
                            "ranking_metrics",
                            "evidence_metrics",
                            "warm_p95_ms",
                            "operational_errors",
                        )
                    }
                    for t in report["trials"]
                ],
            }
        )
    )
    return (
        0
        if report["memory_unchanged"]
        and all(t["operational_errors"] == 0 for t in report["trials"])
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
