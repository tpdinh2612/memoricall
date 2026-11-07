"""Read-only final state/evidence collector. Does not execute QA or acceptance C."""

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "development", "live", "tests"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--context-live", type=Path)
    args = parser.parse_args()
    before, dev, live = [
        json.loads(x.read_text("utf-8")) for x in (args.before, args.development, args.live)
    ]
    config = load_config()
    repo = RagRepository(database_url(config), config)
    actual = repo.snapshot(dense=True)
    previous = repo.snapshot(before["corpus_version"], dense=True)
    expected = DryRun(config).database_snapshot()
    suite = ET.parse(args.tests / "final-tests.xml").getroot().find("testsuite")
    assert suite is not None
    checks = {
        "memory_unchanged": before["memory"] == memory_fingerprint(repo.dsn),
        "protected_unchanged": before["protected"] == protected_hashes(),
        "historical_snapshot_retained": previous["corpus_version"] == before["corpus_version"],
        "current_source_manifest_matches": all(
            actual[k] == expected[k] for k in ("corpus_version", "manifest", "chunks", "documents")
        ),
        "embedding_inputs_unchanged": {c["chunk_id"]: c["content_hash"] for c in actual["chunks"]}
        == {c["chunk_id"]: c["content_hash"] for c in previous["chunks"]},
        "development_40_each_mode_no_errors": all(
            len(t["rows"]) == 40 and not t["operational_errors"] for t in dev["trials"]
        ),
        "default_dense_restored": config.service.mode == "dense"
        and not config.retrieval.hybrid
        and actual["corpus_version"] == dev["restored_default"]["corpus_version"],
        "live_technical_gate": live["technical_gate"],
        "live_current_build": live["config_hash"] == config.config_hash
        and live["manifest"]["corpus_version"] == actual["corpus_version"],
        "no_validation": dev["validation_executed"] == live["validation_executed"] == 0,
        "regression_no_skip_failure_error": all(
            int(suite.get(k, "0")) == 0 for k in ("skipped", "failures", "errors")
        ),
    }
    extra_artifacts = []
    if args.context_live:
        context = json.loads(args.context_live.read_text("utf-8"))
        checks["context_live_current_build"] = (
            context["technical_gate"]
            and context["config_hash"] == config.config_hash
            and context["corpus_version"] == actual["corpus_version"]
            and context["validation_executed"] == 0
        )
        extra_artifacts.append(args.context_live)
    with repo.connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        migrations = conn.execute(
            "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
        ).fetchall()
    migration_files = {p.name[:4]: file_hash(p) for p in (ROOT / "migrations").glob("*.sql")}
    checks["migration_checksums_match"] = all(
        migration_files[r["version"]] == r["sha256"] for r in migrations
    )
    report = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "checks": checks,
        "technical_gate": all(checks.values()),
        "freeze_C": False,
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "config_hash": config.config_hash,
        "corpus_version": actual["corpus_version"],
        "space_id": config.embedding.space_id,
        "vector_count": len(actual["embeddings"]),
        "tests": {k: suite.get(k, "0") for k in ("tests", "failures", "errors", "skipped", "time")},
        "artifacts": {
            str(p).replace("\\", "/"): file_hash(p)
            for p in (
                args.before,
                args.development,
                args.live,
                args.tests / "final-tests.xml",
                *extra_artifacts,
            )
        },
        "code_hashes": {
            str(p.relative_to(ROOT)).replace("\\", "/"): file_hash(p)
            for p in [
                *sorted((ROOT / "src/rag").glob("*.py")),
                ROOT / "src/agent/knowledge.py",
                ROOT / "src/tools/session.py",
                ROOT / "config/rag_metadata.json",
            ]
        },
        "migrations": migrations,
        "answer_generated": False,
        "agent_accepted": False,
        "validation_executed": 0,
    }
    path = ROOT / "artifacts/rag/policy-commerce-20261107" / ("checks-" + uuid4().hex + ".json")
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"path": str(path.relative_to(ROOT)), "checks": checks}))
    return 0 if report["technical_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
