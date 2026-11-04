"""Collect Stage B evidence and read-only DB invariants; no QA or model calls."""

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rag_r2_demo import memory_fingerprint  # noqa: E402
from scripts.rag_r3_demo import file_hash  # noqa: E402
from scripts.rag_stage_b_demo import protected_hashes  # noqa: E402
from src.rag.config import load_config  # noqa: E402
from src.rag.ingest import DryRun  # noqa: E402
from src.rag.repository import RagRepository, database_url  # noqa: E402
from src.tools.session import source_fingerprint  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("live", "tools", "review", "tests"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    live, tools, review = (
        json.loads(p.read_text("utf-8")) for p in (args.live, args.tools, args.review)
    )
    config = load_config()
    dsn = database_url(config)
    repo = RagRepository(dsn, config)
    snapshot = repo.snapshot(dense=True)
    old = repo.snapshot(live["active_before"], dense=True)
    expected = DryRun(config).database_snapshot()
    suite = ET.parse(args.tests / "final-tests.xml").getroot().find("testsuite")
    assert suite is not None
    report = {
        "stage": "B",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "branch": subprocess.check_output(["git", "branch", "--show-current"], text=True).strip(),
        "config_hash": config.config_hash,
        "active_corpus": snapshot["corpus_version"],
        "prior_corpus": old["corpus_version"],
        "prior_snapshot_retained": True,
        "vectors": len(snapshot["embeddings"]),
        "tests": {k: suite.get(k, "0") for k in ("tests", "failures", "errors", "skipped", "time")},
        "artifacts": {
            str(p).replace("\\", "/"): file_hash(p)
            for p in (
                args.live,
                args.tools,
                args.review,
                args.tests / "final-tests.xml",
                args.tests / "final-tests.log",
                args.tests / "test-command.json",
            )
        },
        "code_hashes": {
            str(p.relative_to(ROOT)).replace("\\", "/"): file_hash(p)
            for p in (
                *sorted((ROOT / "src/rag").glob("*.py")),
                *sorted((ROOT / "src/tools").glob("*.py")),
                ROOT / "src/agent/harness.py",
                ROOT / "src/agent/knowledge.py",
                ROOT / "src/agent/knowledge_responder.py",
                ROOT / "tests/rag/test_stage_b.py",
                *sorted((ROOT / "scripts").glob("rag_stage_b*.py")),
            )
        },
        "qa_count": 0,
        "validation_run": False,
        "answer_generated": False,
        "real_agent_used": False,
    }
    report["source_manifest_matches"] = all(
        snapshot[k] == expected[k] for k in ("corpus_version", "manifest", "documents", "chunks")
    )
    report["protected_source_bytes_unchanged"] = protected_hashes() == live["protected_before"]
    report["memory_unchanged"] = memory_fingerprint(dsn) == live["memory_before"]
    report["backend_matches"] = (
        source_fingerprint() == live["tool_backend_hash"] == tools["backend_hash"]
    )
    old_inputs = {c["chunk_id"]: c["content_hash"] for c in old["chunks"]}
    new_inputs = {c["chunk_id"]: c["content_hash"] for c in snapshot["chunks"]}
    report["input_set_matches_A"] = old_inputs == new_inputs
    if report["input_set_matches_A"]:
        previous = {e["chunk_id"]: e["embedding"] for e in old["embeddings"]}
        report["stored_vector_max_abs_diff_vs_A"] = max(
            abs(a - b)
            for e in snapshot["embeddings"]
            for a, b in zip(e["embedding"], previous[e["chunk_id"]], strict=True)
        )
        report["vector_comparison_kind"] = "stored_vs_stored_not_fresh_process_recompute"
    with repo.connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        migrations = conn.execute(
            "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
        ).fetchall()
    report["migrations"] = migrations
    report["migrations_unchanged"] = [list(r.values()) for r in migrations] == live[
        "migrations_before"
    ]
    checks = [
        report[k]
        for k in (
            "source_manifest_matches",
            "protected_source_bytes_unchanged",
            "memory_unchanged",
            "backend_matches",
            "migrations_unchanged",
        )
    ]
    checks += [
        live["technical_demo_gate"],
        tools["gate"],
        review["checks_count"] == 20,
        report["config_hash"] == live["config_hash"],
        all(int(report["tests"][k]) == 0 for k in ("failures", "errors", "skipped")),
    ]
    report["technical_checks_passed"] = all(checks)
    report["gates"] = {
        "service_DB_E5": "technical_demo_only",
        "context_reference_mock": "technical_demo_only",
        "tools_reference_mock": "technical_demo_only",
        "production_authorization": "open",
        "received_on": "open_backend_missing",
        "provider": "open_user_confirmed_unavailable",
        "agent": "open_no_real_LLM_trace",
        "A_R4_R5_quality": "open",
        "C_freeze_ready": False,
        "R7_acceptance": False,
    }
    output = ROOT / "artifacts/rag/stage-b-20261104" / ("checks-" + uuid4().hex + ".json")
    output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", "utf-8")
    print(
        json.dumps(
            {
                "report": str(output.relative_to(ROOT)),
                "technical_checks_passed": report["technical_checks_passed"],
            }
        )
    )
    return 0 if report["technical_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
