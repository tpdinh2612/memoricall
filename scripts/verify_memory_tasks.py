"""Reproducible PM-003/MEM-002 checks without overwriting MEM-001 evidence."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg

from scripts.import_crm_seed import DEFAULT_DSN

ROOT = Path(__file__).resolve().parents[1]


def verify(task: str, with_postgres: bool):
    env = dict(os.environ, PGCONNECT_TIMEOUT="5", PYTHONIOENCODING="utf-8")
    if with_postgres:
        env["TEST_DATABASE_URL"] = env.get("TEST_DATABASE_URL", DEFAULT_DSN)
    else:
        env.pop("TEST_DATABASE_URL", None)
    slug = task.lower().replace("-", "")
    temp = ROOT / ".pytest-tmp" / str(uuid4())
    temp.parent.mkdir(exist_ok=True)
    report_path = ROOT / "reports" / f"{slug}_verification.json"
    report_path.parent.mkdir(exist_ok=True)
    junit = ROOT / "reports" / f"{slug}-tests.xml"
    checks = [
        ("lint", ["-m", "ruff", "check", "--no-cache", "src", "scripts", "tests"]),
        ("format", ["-m", "ruff", "format", "--check", "--no-cache", "src", "scripts", "tests"]),
        ("schema_drift", ["-m", "scripts.generate_schemas", "--check"]),
        ("typecheck", ["-m", "pyright"]),
        (
            "pytest",
            [
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--basetemp",
                str(temp),
                "--junitxml",
                str(junit),
            ],
        ),
    ]
    if task == "PM-003":
        checks[-1][1].extend(["tests/test_contracts.py", "tests/test_pm003_contracts.py"])
    report = {
        "task": task,
        "status": "failed",
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": "full regression and PostgreSQL" if with_postgres else "unit/schema only",
        "checks": [],
        "team_contract_review": "pending Vinh / Phung Dinh",
    }

    def save():
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf-8")

    for name, args in checks:
        result = subprocess.run(
            [sys.executable, *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        report["checks"].append({"stage": name, "exit_code": result.returncode})
        if result.returncode:
            save()
            print(f"FAILED: {name}. Rerun the failing command for local diagnostics.")
            raise SystemExit(1)
        print(result.stdout.strip())
    tree = ET.parse(junit).getroot()
    totals = {
        key: sum(int(s.get(key, 0)) for s in tree.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }
    report["tests"] = totals
    if with_postgres and totals["skipped"]:
        save()
        raise SystemExit("PostgreSQL verification cannot skip tests")
    if task in ("MEM-002", "MEMORY-SERVICES") and with_postgres:
        try:
            dsn = env["TEST_DATABASE_URL"]
            if task == "MEM-002":
                from scripts.demo_mem002 import run_demo
            else:
                from scripts.demo_memory_services import run_demo
            report["demo"] = run_demo(dsn)
            with psycopg.connect(dsn) as conn:
                report["database"] = {
                    "postgresql": conn.execute("SHOW server_version").fetchone()[0],
                    "pgvector": conn.execute(
                        "SELECT extversion FROM pg_extension WHERE extname='vector'"
                    ).fetchone()[0],
                }
        except Exception:
            report["failed_stage"] = "postgres_demo"
            save()
            raise SystemExit("Database demo failed; rerun the task demo locally") from None
    report["schema_sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((ROOT / "schemas").glob("*.json"))
    }
    report["status"] = (
        "passed" if with_postgres or task == "PM-003" else "unit_passed_db_not_verified"
    )
    save()
    print(json.dumps({"task": task, "status": report["status"], "tests": totals}))


def main(task: str):
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-postgres", action="store_true")
    args = parser.parse_args()
    verify(task, args.with_postgres)
