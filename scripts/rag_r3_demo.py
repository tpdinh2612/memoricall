"""R3 live acceptance: cached real E5, additive migration, exact DB search, restart.

Never resets DB/volumes/Memory. Saves a new report for every invocation. Labels
are not loaded; semantic cases are independently authored paraphrase smoke only.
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
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rag_r2_demo import memory_fingerprint  # noqa: E402
from src.rag.config import digest, load_config  # noqa: E402
from src.rag.embeddings import PINNED_FILES, validate_vector  # noqa: E402
from src.rag.models import CorpusError  # noqa: E402
from src.rag.preflight import (  # noqa: E402
    cache_root,
    database_check,
    dependency_check,
    hardware_check,
)
from src.rag.repository import RagRepository, database_url  # noqa: E402

SMOKE_QUERIES = (
    "Áo chật muốn đổi cỡ khác có tốn tiền không?",
    "Tôi vừa nhận áo nhưng mặc bị bó, lần đầu gửi lại để lấy cỡ rộng hơn thì ai chịu cước?",
    "Không có tiền mặt lúc nhận hàng, tôi có thể trả bằng cách nào?",
    "Nhà có nhiều bụi mịn, thiết bị làm sạch không khí nào phù hợp phòng nhỏ?",
)


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> int:
    config = load_config()
    dsn = database_url(config)
    output = ROOT / "artifacts/rag/r3-20261103" / ("live-" + uuid4().hex + ".json")
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "stage": "R3",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "branch": subprocess.check_output(["git", "branch", "--show-current"], text=True).strip(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "database_before_read_only": database_check(config),
        "dependencies": dependency_check(),
        "hardware": hardware_check(),
        "config": config.model_dump(),
        "config_hash": config.config_hash,
        "qa_count": 0,
        "agent_used": False,
        "answer_generated": False,
        "model_downloaded": False,
        "dense_live_gate": False,
        "steps": [],
    }

    def save():
        output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")

    def run(args: list[str], expected=0) -> dict:
        started = perf_counter()
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/rag_cli.py"), *args],
            cwd=ROOT,
            env=os.environ
            | {"PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            check=False,
        )
        try:
            result = json.loads(proc.stdout)
        except ValueError:
            result = {"status": "non_json_failure"}
        report["steps"].append(
            {
                "command": ["scripts/rag_cli.py", *args],
                "exit_code": proc.returncode,
                "expected_exit_code": expected,
                "process_ms": (perf_counter() - started) * 1000,
                "result": result,
            }
        )
        save()
        if proc.returncode != expected:
            raise CorpusError("LIVE_DEMO_STEP_FAILED")
        return result

    try:
        if report["branch"] != "feat/rag-pipeline":
            raise CorpusError("UNEXPECTED_BRANCH")
        if report["database_before_read_only"]["status"] != "ok":
            raise CorpusError("LIVE_DB_UNAVAILABLE")
        report["memory_before"] = memory_fingerprint(dsn)
        snapshot_path = (
            cache_root(config)
            / "models--intfloat--multilingual-e5-small"
            / "snapshots"
            / config.embedding.revision
        )
        report["model_cache_hashes"] = {
            name: file_hash(snapshot_path / name) for name in PINNED_FILES
        }
        if report["model_cache_hashes"] != PINNED_FILES:
            raise CorpusError("MODEL_CACHE_DRIFT")
        report["protected_hashes"] = {
            str(p.relative_to(ROOT)).replace("\\", "/"): file_hash(p)
            for base in (
                "policy",
                "rag",
                "artifacts/rag/r0-20261103",
                "artifacts/rag/r1-20261103",
                "artifacts/rag/r2-20261103",
            )
            for p in sorted((ROOT / base).rglob("*"))
            if p.is_file()
        }
        run(["migrate"])
        run(["migrate"])
        first = run(["ingest", "--dense"])
        second = run(["ingest", "--dense"])
        if first["corpus_version"] != second["corpus_version"] or second["status"] != "duplicate":
            raise CorpusError("REINGEST_IDENTITY_FAILED")
        manifest = run(["ingest", "--dense", "--dry-run"])
        if manifest["corpus_version"] != first["corpus_version"]:
            raise CorpusError("MANIFEST_VERSION_DRIFT")
        report["corpus_version"] = first["corpus_version"]
        report["space_id"] = config.embedding.space_id
        report["roundtrip"] = run(["verify-dense", "--warm-query", SMOKE_QUERIES[0]])
        queries = [
            run(["query", q, "--mode", "dense", "--top-k", "5", "--show-text"])
            for q in SMOKE_QUERIES
        ]
        restarted = run(
            ["query", SMOKE_QUERIES[0], "--mode", "dense", "--top-k", "5", "--show-text"]
        )
        report["restart_same_ids_scores"] = restarted["hits"] == queries[0]["hits"]
        run(["query", "đổi size lần đầu", "--top-k", "5"])
        report["wrong_space_demo"] = run(
            ["query", SMOKE_QUERIES[0], "--mode", "dense", "--space-id", "f" * 64], 1
        )
        r2 = json.loads((ROOT / "artifacts/rag/r2-20261103/checks.json").read_text("utf-8"))
        report["lexical_only_demo"] = run(
            [
                "query",
                SMOKE_QUERIES[0],
                "--mode",
                "dense",
                "--corpus-version",
                r2["r2_corpus_version"],
            ],
            1,
        )
        try:
            validate_vector([1, 0], config.embedding.dimension)
        except CorpusError as exc:
            report["wrong_dimension_python_demo"] = str(exc)
        repository = RagRepository(dsn, config)
        snapshot = repository.snapshot(dense=True)
        report["stored_vector_hash"] = digest(snapshot["embeddings"])
        with repository.connect() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            report["database_identity"] = conn.execute(
                "SELECT current_database() AS database,"
                "current_setting('transaction_read_only') AS read_only"
            ).fetchone()
            report["migrations"] = conn.execute(
                "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
            ).fetchall()
            report["dimensions"] = conn.execute(
                "SELECT e.space_id,vector_dims(embedding) AS dimension,count(*) AS n,"
                "min(vector_norm(embedding)) AS min_norm,max(vector_norm(embedding)) AS max_norm "
                "FROM rag.embeddings e WHERE corpus_version=%s GROUP BY 1,2",
                (first["corpus_version"],),
            ).fetchall()
            report["stored_inputs"] = conn.execute(
                "SELECT c.chunk_id,c.parent_chunk_id,c.source_path,c.source_hash,"
                "e.embedding_input_hash "
                "FROM rag.embeddings e JOIN rag.chunks c USING(corpus_version,chunk_id) "
                "WHERE e.corpus_version=%s AND e.space_id=%s ORDER BY c.chunk_id",
                (first["corpus_version"], config.embedding.space_id),
            ).fetchall()
        # Negative dimension demo is SELECT-only, so no invalid write touches the live DB.
        import psycopg

        with repository.connect() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            try:
                conn.execute("SELECT %s::vector(384)", ("[1,0]",))
            except psycopg.Error as exc:
                report["wrong_dimension_db_demo"] = {
                    "error_type": type(exc).__name__,
                    "sqlstate": exc.sqlstate,
                }
                conn.rollback()
        report["memory_after"] = memory_fingerprint(dsn)
        report["memory_unchanged"] = report["memory_before"] == report["memory_after"]
        report["code_hashes"] = {
            str(p.relative_to(ROOT)).replace("\\", "/"): file_hash(p)
            for base in ("src/rag", "migrations")
            for p in sorted((ROOT / base).glob("*"))
            if p.is_file()
        }
        report["lock_split_targets_hashes"] = {
            p: file_hash(ROOT / p) for p in r2["config_lock_split_targets_sha256"]
        }
        report["semantic_review"] = {
            "status": "pending_manual_review",
            "qa_labels_used": False,
            "benchmark_60_run": False,
        }
        report["dense_live_gate"] = all(
            (
                first["dense_ready"],
                report["restart_same_ids_scores"],
                report["memory_unchanged"],
                report["stored_vector_hash"] == report["roundtrip"]["stored_vector_hash"],
                report["roundtrip"]["cache_reused_without_forward"],
                report["wrong_space_demo"].get("code") == "EMBEDDING_SPACE_MISMATCH",
                report["lexical_only_demo"].get("code") == "DENSE_NOT_READY",
                report.get("wrong_dimension_python_demo") == "EMBEDDING_DIMENSION_MISMATCH",
                report.get("wrong_dimension_db_demo", {}).get("sqlstate") == "22000",
            )
        )
    except Exception as exc:
        report["error"] = {
            "error_type": type(exc).__name__,
            "code": str(exc) if isinstance(exc, CorpusError) else None,
        }
    save()
    print(
        json.dumps(
            {
                "artifact": str(output.relative_to(ROOT)),
                "dense_live_gate": report["dense_live_gate"],
                "error": report.get("error"),
            }
        )
    )
    return 0 if report["dense_live_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
