"""Explicit live R2 demo: additive migrate, lexical ingest/reingest, SELECT and new-process query.

Uses configured RAG_DATABASE_URL/DATABASE_URL; never starts/resets DB or changes Memory rows.
Output contains only metadata, hashes, IDs and scores. Run from the repository root.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from src.rag.config import digest, load_config  # noqa: E402
from src.rag.preflight import database_check  # noqa: E402
from src.rag.repository import database_url  # noqa: E402


def memory_fingerprint(dsn: str) -> dict:
    with psycopg.connect(dsn, options="-c default_transaction_read_only=on") as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        tables = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='memory' "
            "AND tablename <> 'schema_migrations' ORDER BY tablename"
        ).fetchall()
        return {
            name: list(
                conn.execute(
                    sql.SQL(
                        "SELECT count(*),md5(COALESCE(string_agg(r,'|' ORDER BY r),'')) "
                        "FROM (SELECT to_jsonb(t)::text AS r FROM {} t) q"
                    ).format(sql.Identifier("memory", name))
                ).fetchone()
                or ()
            )
            for (name,) in tables
        }


def main() -> int:
    config = load_config()
    dsn = database_url(config)
    output = ROOT / "artifacts/rag/r2-20261103"
    output.mkdir(parents=True, exist_ok=True)
    check = database_check(config)
    if check["status"] != "ok":
        print(json.dumps({"live_gate": False, "database": check}))
        return 1
    before = memory_fingerprint(dsn)
    steps = []
    for args in (
        ["migrate"],
        ["ingest"],
        ["ingest"],
        ["query", "đổi size lần đầu", "--top-k", "5"],
        ["query", "đổi size lần đầu", "--top-k", "3"],
    ):
        started = perf_counter()
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/rag_cli.py"), *args],
            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=180,
        )
        result = json.loads(proc.stdout)
        steps.append(
            {
                "command": ["scripts/rag_cli.py", *args],
                "exit_code": proc.returncode,
                "process_ms": (perf_counter() - started) * 1000,
                "result": result,
            }
        )
        if proc.returncode:
            raise RuntimeError("LIVE_DEMO_STEP_FAILED")
    with psycopg.connect(dsn, options="-c default_transaction_read_only=on") as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        migrations = dict(
            conn.execute(
                "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
            ).fetchall()
        )
        documents = conn.execute(
            "SELECT d.corpus_version,d.source_path,d.source_hash FROM rag.documents d "
            "JOIN rag.active_corpus a USING(corpus_version) ORDER BY d.source_path"
        ).fetchall()
        chunks = conn.execute(
            "SELECT c.chunk_id,c.parent_chunk_id,c.source_path,c.source_hash,c.content_hash,"
            "c.token_count,c.metadata->>'disclosure' FROM rag.chunks c "
            "JOIN rag.active_corpus a USING(corpus_version) ORDER BY c.chunk_id"
        ).fetchall()
    baseline = json.loads((ROOT / "artifacts/rag/r0-20261103/baseline.json").read_text())
    for name, checksum in baseline["migration_files"].items():
        assert migrations[Path(name).name[:4]] == checksum
    after = memory_fingerprint(dsn)
    report = {
        "stage": "R2",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "branch": subprocess.check_output(["git", "branch", "--show-current"], text=True).strip(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "database_before_read_only": check,
        "steps": steps,
        "select_documents_columns": ["corpus_version", "source_path", "source_hash"],
        "select_documents": documents,
        "select_chunks_columns": [
            "chunk_id",
            "parent_chunk_id",
            "source_path",
            "source_hash",
            "content_hash",
            "token_count",
            "disclosure",
        ],
        "select_chunks": chunks,
        "migration_checksums": migrations,
        "memory_before": before,
        "memory_after": after,
        "memory_unchanged": before == after,
        "config_hash": config.config_hash,
        "dense_ready": False,
        "model_forward_used": False,
        "agent_used": False,
        "qa_used_for_ranking": False,
        "source_files": {
            str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for base in ("src/rag", "migrations")
            for p in sorted((ROOT / base).glob("*"))
            if p.is_file()
        },
    }
    report["lexical_live_gate"] = before == after and bool(steps[3]["result"]["hits"])
    (output / "live-demo.json").write_text(
        json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "artifact": str(output.relative_to(ROOT)),
                "lexical_live_gate": report["lexical_live_gate"],
                "memory_unchanged": before == after,
                "snapshot_hash": digest(report["select_chunks"]),
            }
        )
    )
    return 0 if report["lexical_live_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
