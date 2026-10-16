"""One-command verification, with a PII-free evidence report."""

import argparse
import importlib.metadata
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg

from scripts.demo_mem001 import run_demo
from scripts.import_crm_seed import DEFAULT_DSN

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-postgres", action="store_true")
    args = parser.parse_args()
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    env = os.environ.copy()
    if args.with_postgres:
        env["TEST_DATABASE_URL"] = env.get("TEST_DATABASE_URL", DEFAULT_DSN)
    else:
        env.pop("TEST_DATABASE_URL", None)
    # A fresh directory within this repo avoids deleting any existing temp files.
    temp = ROOT / ".pytest-tmp" / str(uuid4())
    temp.parent.mkdir(exist_ok=True)
    commands = [
        [sys.executable, "-m", "ruff", "check", "--no-cache", "src", "scripts", "tests"],
        [
            sys.executable,
            "-m",
            "ruff",
            "format",
            "--check",
            "--no-cache",
            "src",
            "scripts",
            "tests",
        ],
        [sys.executable, "-m", "scripts.generate_schemas", "--check"],
        [sys.executable, "-m", "pyright"],
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--basetemp",
            str(temp),
            "--junitxml",
            str(reports / "mem001-tests.xml"),
        ],
    ]
    report = {
        "task": "MEM-001",
        "status": "failed",
        "scope": "PostgreSQL integration" if args.with_postgres else "unit/schema only",
        "generated_at": datetime.now(UTC).isoformat(),
        "checks": [],
    }
    for index, command in enumerate(commands):
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        report["checks"].append(
            {
                "stage": ["lint", "format", "schema_drift", "typecheck", "pytest"][index],
                "exit_code": result.returncode,
            }
        )
        if result.returncode:
            # Detailed diagnostics stay in developer's local test invocation, not evidence exports.
            (reports / "mem001_verification.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
            print(f"Verification failed at stage {index + 1}; rerun that command locally.")
            raise SystemExit(1)
        print(result.stdout.strip())
    suite = ET.parse(reports / "mem001-tests.xml").getroot()
    totals = {
        key: sum(int(s.get(key, 0)) for s in suite.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }
    report["tests"] = totals
    if args.with_postgres:
        if totals["skipped"]:
            raise SystemExit("Database verification must not skip tests")
        dsn = env["TEST_DATABASE_URL"]
        report["demo"] = run_demo(dsn)
        with psycopg.connect(dsn) as conn:
            report["database"] = {
                "postgresql": conn.execute("SHOW server_version").fetchone()[0],
                "pgvector": conn.execute(
                    "SELECT extversion FROM pg_extension WHERE extname='vector'"
                ).fetchone()[0],
            }
    report["environment"] = {
        "python": sys.version.split()[0],
        **{
            name: importlib.metadata.version(name)
            for name in ("pydantic", "psycopg", "jsonschema", "pytest")
        },
    }
    report["status"] = "passed" if args.with_postgres else "unit_passed_db_not_verified"
    (reports / "mem001_verification.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"status": report["status"], "tests": totals}))


if __name__ == "__main__":
    main()
