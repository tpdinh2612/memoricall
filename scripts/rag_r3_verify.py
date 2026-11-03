"""Run RAG and migration regression tests in UUID databases owned by this run.

RAG_TEST_ADMIN_URL must name a PostgreSQL endpoint with CREATE DATABASE permission.
No migration or test writes are performed against the administrator's database.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    admin_url = os.environ.get("RAG_TEST_ADMIN_URL")
    if not admin_url:
        print("Set RAG_TEST_ADMIN_URL; refusing to run a partially skipped DB gate")
        return 2
    name = "test_rag_r3_regression_" + uuid4().hex
    report_dir = ROOT / "reports/rag/r3" / uuid4().hex
    report_dir.mkdir(parents=True, exist_ok=True)
    args = [
        sys.executable,
        "-m",
        "pytest",
        "tests/rag",
        "tests/test_memory_migrations.py",
        "-q",
        "--basetemp",
        ".pytest-tmp-r3-final-" + uuid4().hex,
        "-p",
        "no:cacheprovider",
        "--junitxml=" + str(report_dir / "final-tests.xml"),
    ]
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        result = subprocess.run(
            args,
            cwd=ROOT,
            env=os.environ
            | {
                "TEST_DATABASE_URL": make_conninfo(admin_url, dbname=name),
                "PYTHONIOENCODING": "utf-8",
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        (report_dir / "final-tests.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        (report_dir / "test-command.json").write_text(
            json.dumps(
                {
                    "args": args[1:],
                    "exit_code": result.returncode,
                    "database_ownership": (
                        "UUID databases created and dropped by tests; "
                        "parent regression DB owned by scripts/rag_r3_verify.py"
                    ),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(result.stdout + result.stderr)
        print("Reports: " + str(report_dir.relative_to(ROOT)))
        if result.returncode == 0:
            suite = ET.parse(report_dir / "final-tests.xml").getroot().find("testsuite")
            if suite is None or any(
                int(suite.get(k, "0")) for k in ("skipped", "errors", "failures")
            ):
                return 1
        return result.returncode
    finally:
        assert name.startswith("test_rag_r3_regression_")
        assert len(name) == len("test_rag_r3_regression_") + 32
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


if __name__ == "__main__":
    raise SystemExit(main())
