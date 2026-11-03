"""Collect final R4 checks without changing historical evidence or database state."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rag_r2_demo import memory_fingerprint  # noqa: E402
from scripts.rag_r3_demo import file_hash  # noqa: E402
from src.rag.config import load_config  # noqa: E402
from src.rag.repository import RagRepository, database_url  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--tests", type=Path, required=True, help="directory with final-tests.xml")
    parser.add_argument(
        "--output", type=Path, default=ROOT / "artifacts/rag/r4-20261103/checks.json"
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "artifacts/rag") or output.suffix != ".json":
        raise ValueError("OUTPUT_OUTSIDE_ARTIFACT_DIRECTORY")
    config = load_config()
    live = json.loads(args.live.read_text("utf-8"))
    report = {
        "stage": "R4",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "branch": subprocess.check_output(["git", "branch", "--show-current"], text=True).strip(),
        "config_hash": config.config_hash,
        "commands": [],
        "live_report": str(args.live).replace("\\", "/"),
        "live_sha256": file_hash(args.live),
        "benchmark_60_run": False,
        "agent_used": False,
        "answer_generated": False,
    }
    files = [
        "src/rag",
        "scripts/rag_cli.py",
        "scripts/rag_r3_verify.py",
        "scripts/rag_r4_demo.py",
        "scripts/rag_r4_verify.py",
        "scripts/rag_r4_checks.py",
    ]
    locked = [
        "policy",
        "rag",
        "catalog",
        "data/btc",
        "src/agent",
        "src/tools",
        "src/memory",
        "src/contracts",
        "schemas",
        "fixtures/knowledge/contract_examples.json",
        "migrations",
        "config/rag_metadata.json",
        "uv.lock",
        "requirements/rag-win-py312.lock",
        "docs/rag/validation_manifest.json",
        "docs/rag/acceptance.toml",
        *[f"artifacts/rag/r{n}-20261103" for n in range(4)],
    ]
    commands = [
        [sys.executable, "-m", "ruff", "check", *files, "tests/rag"],
        [sys.executable, "-m", "ruff", "format", "--check", *files, "tests/rag"],
        [sys.executable, "-m", "pyright", *files],
        [sys.executable, "-m", "scripts.validate_scenario_handoff", "--check-schemas"],
        [sys.executable, "scripts/rag_validation_manifest.py"],
        ["uv", "--cache-dir", ".uv-cache", "lock", "--check", "--offline"],
        ["uv", "--cache-dir", ".uv-cache", "pip", "check", "--python", ".venv/Scripts/python.exe"],
        ["git", "diff", "--check"],
        ["git", "diff", "--quiet", "HEAD", "--", *locked],
    ]
    for command in commands:
        proc = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
            check=False,
        )
        report["commands"].append(
            {
                "command": command,
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        )
    xml = args.tests / "final-tests.xml"
    suite = ET.parse(xml).getroot().find("testsuite")
    assert suite is not None
    report["tests"] = {
        k: suite.get(k, "0") for k in ("tests", "failures", "errors", "skipped", "time")
    }
    report["test_artifacts"] = {
        str(p).replace("\\", "/"): file_hash(p)
        for p in (xml, args.tests / "final-tests.log", args.tests / "test-command.json")
    }
    repo = RagRepository(database_url(config), config)
    snapshot = repo.snapshot(dense=True)
    report["active_corpus_version"] = snapshot["corpus_version"]
    report["vectors"] = len(snapshot["embeddings"])
    report["code_hashes"] = {
        str(p.relative_to(ROOT)).replace("\\", "/"): file_hash(p)
        for p in sorted((ROOT / "src/rag").glob("*.py"))
    }
    with repo.connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        report["migrations"] = conn.execute(
            "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
        ).fetchall()
        report["retained_corpora"] = conn.execute(
            "SELECT corpus_version,status FROM rag.corpora ORDER BY corpus_version"
        ).fetchall()
    previous = json.loads(
        (ROOT / "artifacts/rag/r3-20261103/live-464746674ec74703bdbecbf92c5d61b7.json").read_text(
            "utf-8"
        )
    )
    old_migrations = {
        Path(name).name.split("_", 1)[0]: checksum
        for name, checksum in previous["code_hashes"].items()
        if name.startswith("migrations/")
    }
    report["migration_checksums_0001_0005_unchanged"] = (
        {row["version"]: row["sha256"] for row in report["migrations"]}
        == old_migrations
        == {
            path.name.split("_", 1)[0]: file_hash(path)
            for path in (ROOT / "migrations").glob("*.sql")
        }
    )
    precheck = json.loads((ROOT / "artifacts/rag/r4-20261103/precheck.json").read_text("utf-8"))
    report["memory_fingerprint"] = memory_fingerprint(repo.dsn)
    report["memory_unchanged_from_precheck"] = report["memory_fingerprint"] == precheck["memory"]
    report["live_code_and_config_match"] = (
        report["code_hashes"] == live["code_hashes"]
        and config.config_hash == live["config_hash"]
        and snapshot["corpus_version"] == live["corpus_version"]
    )
    report["technical_checks_passed"] = (
        all(c["exit_code"] == 0 for c in report["commands"])
        and all(int(report["tests"][k]) == 0 for k in ("failures", "errors", "skipped"))
        and all(
            report[k]
            for k in (
                "migration_checksums_0001_0005_unchanged",
                "memory_unchanged_from_precheck",
                "live_code_and_config_match",
            )
        )
        and live["gate"]
    )
    report["gates"] = {
        "technical_service_demo": report["technical_checks_passed"],
        "r4_full_service_quality_acceptance": "not_established",
        "reason": (
            "limited intent coverage; date/SKU provenance and COD dispute open; "
            "no full answer/quality review"
        ),
        "r5_r8": "not_run",
    }
    assert not output.exists(), "Refusing to overwrite historical checks"
    output.write_text(
        json.dumps(report, ensure_ascii=True, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {"report": str(output.relative_to(ROOT)), "passed": report["technical_checks_passed"]}
        )
    )
    return 0 if report["technical_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
