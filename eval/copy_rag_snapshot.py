"""Copy a verified, read-only RAG snapshot into one owned evaluation seed.

Only rag.* corpus/config/chunk/embedding rows are copied. No customer, session,
memory, order, transcript, or evaluator data is read from the source database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.types.json import Jsonb

from src.rag.config import ROOT, digest, load_config
from src.rag.embeddings import space_description
from src.rag.repository import RagRepository


RAG_TABLES = (
    "corpora", "documents", "chunks", "active_corpus", "embedding_spaces",
    "embeddings", "dense_corpora",
)


def _emit(stage: str, **details: object) -> None:
    print(json.dumps({"stage": stage, **details}, ensure_ascii=True), flush=True)


def _fingerprint(snapshot: dict) -> str:
    body = json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def _schema_signature(conn) -> dict:
    rows = conn.execute(
        "SELECT table_name,ordinal_position,column_name,data_type,udt_name,is_nullable "
        "FROM information_schema.columns WHERE table_schema='rag' "
        "ORDER BY table_name,ordinal_position").fetchall()
    columns = {}
    for table, order, name, data_type, udt_name, nullable in rows:
        columns.setdefault(table, []).append(
            (order, name, data_type, udt_name, nullable))
    extension = conn.execute(
        "SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
    indexes = conn.execute(
        "SELECT tablename,indexname,indexdef FROM pg_indexes "
        "WHERE schemaname='rag' ORDER BY tablename,indexname").fetchall()
    return {"columns": columns, "vector_extension": extension[0] if extension else None,
            "indexes": indexes}


def _counts(conn) -> dict[str, int]:
    return {table: conn.execute(f"SELECT count(*) FROM rag.{table}").fetchone()[0]
            for table in RAG_TABLES}


def _insert_snapshot(conn, snapshot: dict, config) -> None:
    corpora = (snapshot["corpus_version"], snapshot["corpus_version"],
               Jsonb(snapshot["manifest"]), Jsonb(snapshot["lexical_config"]),
               snapshot["lexical_config_hash"], snapshot["status"])
    conn.execute(
        "INSERT INTO rag.corpora(corpus_version,manifest_hash,manifest,lexical_config,"
        "lexical_config_hash,status) VALUES(%s,%s,%s,%s,%s,%s)", corpora)
    for row in snapshot["documents"]:
        conn.execute("INSERT INTO rag.documents VALUES(%s,%s,%s)",
                     (snapshot["corpus_version"], row["source_path"], row["source_hash"]))
    for row in snapshot["chunks"]:
        conn.execute(
            "INSERT INTO rag.chunks(corpus_version,chunk_id,parent_chunk_id,ordinal,"
            "source_path,source_hash,retrieval_text,content_hash,projection_hash,token_count,"
            "metadata,source_spans) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (snapshot["corpus_version"], row["chunk_id"], row["parent_chunk_id"],
             row["ordinal"], row["source_path"], row["source_hash"], row["retrieval_text"],
             row["content_hash"], row["projection_hash"], row["token_count"],
             Jsonb(row["metadata"]), Jsonb(row["source_spans"])))
    description = space_description(config)
    conn.execute("INSERT INTO rag.embedding_spaces VALUES(%s,%s,%s,%s)",
                 (snapshot["space_id"], config.embedding.dimension, Jsonb(description),
                  digest(description)))
    inputs = {row["chunk_id"]: row["content_hash"] for row in snapshot["chunks"]}
    register_vector(conn)
    for row in snapshot["embeddings"]:
        conn.execute("INSERT INTO rag.embeddings VALUES(%s,%s,%s,%s,%s,%s)",
                     (snapshot["corpus_version"], row["chunk_id"], snapshot["space_id"],
                      row["dimension"], row["embedding_input_hash"], Vector(row["embedding"])))
    conn.execute("INSERT INTO rag.dense_corpora(corpus_version,space_id,input_set_hash) "
                 "VALUES(%s,%s,%s)",
                 (snapshot["corpus_version"], snapshot["space_id"], digest(inputs)))
    conn.execute("INSERT INTO rag.active_corpus(singleton,corpus_version) VALUES(true,%s)",
                 (snapshot["corpus_version"],))


def copy_snapshot(run_id: str, source_role: str = "baseline") -> dict:
    if source_role not in {"baseline", "full"}:
        raise ValueError("RAG source must be baseline or full")
    values = dotenv_values(ROOT / ".env")
    source_dsn = values.get("BASELINE_DSN" if source_role == "baseline" else "FULL_DSN")
    base_dsn = values.get("DATABASE_URL")
    target_name = f"btc_m1_seed_{run_id}"
    if not source_dsn or not base_dsn:
        raise RuntimeError("RAG snapshot copy needs BASELINE_DSN/FULL_DSN and DATABASE_URL")
    loaded_config = load_config()
    # Copy/readback walks all projected chunks and 97 vectors; the normal query
    # timeout is intentionally short for online search, but not for snapshot I/O.
    config = loaded_config.model_copy(update={
        "database": loaded_config.database.model_copy(update={
            "connect_timeout_seconds": 10, "statement_timeout_ms": 30000})})
    _emit("source_snapshot_readonly_start", role=source_role)
    source_repo = RagRepository(source_dsn, config)
    snapshot = source_repo.snapshot(dense=True)
    source_hash = _fingerprint(snapshot)
    _emit("source_snapshot_verified", corpus=snapshot["corpus_version"],
          documents=len(snapshot["documents"]), chunks=len(snapshot["chunks"]),
          embeddings=len(snapshot["embeddings"]), space_id=snapshot["space_id"],
          dimension=config.embedding.dimension, fingerprint=source_hash,
          model_loading="not_required", downloads="not_required",
          embedding_computation="not_required")

    # Check the second pre-verified arm to catch stale/different snapshot copies.
    other_role = "full" if source_role == "baseline" else "baseline"
    other_dsn = values.get("FULL_DSN" if other_role == "full" else "BASELINE_DSN")
    if not other_dsn:
        raise RuntimeError(f"{other_role.upper()}_DSN is not configured")
    other = RagRepository(other_dsn, config).snapshot(dense=True)
    if _fingerprint(other) != source_hash:
        raise RuntimeError("Verified Baseline/Full RAG snapshots are not equivalent")
    _emit("source_arm_parity_verified", roles=[source_role, other_role],
          fingerprint=source_hash)

    target_dsn = make_conninfo(base_dsn, dbname=target_name)
    with psycopg.connect(target_dsn, autocommit=True) as probe:
        actual_name = probe.execute("SELECT current_database()").fetchone()[0]
        if actual_name != target_name:
            raise RuntimeError("Refusing RAG restore outside the named evaluation seed")
        source_signature = None
        with psycopg.connect(source_dsn, options="-c default_transaction_read_only=on") as source:
            source_signature = _schema_signature(source)
        target_signature = _schema_signature(probe)
        if source_signature != target_signature:
            raise RuntimeError("Source and seed RAG schema/index/pgvector signatures differ")
        current = _counts(probe)
        if all(value == 0 for value in current.values()):
            _emit("target_empty_restore_start", database=target_name,
                  tables=list(RAG_TABLES), expected_rows={
                      "corpora": 1, "documents": len(snapshot["documents"]),
                      "chunks": len(snapshot["chunks"]), "embeddings": len(snapshot["embeddings"]),
                  }, database_locks="transaction-scoped; fail on conflict")
            with probe.transaction():
                _insert_snapshot(probe, snapshot, config)
            _emit("target_restore_committed", database=target_name)
        else:
            _emit("target_existing_snapshot_check", database=target_name, counts=current)
            restored = RagRepository(target_dsn, config).snapshot(dense=True)
            if _fingerprint(restored) != source_hash:
                raise RuntimeError("Seed contains a partial or different RAG snapshot")

    _emit("target_readback_start", database=target_name)
    restored = RagRepository(target_dsn, config).snapshot(dense=True)
    target_hash = _fingerprint(restored)
    if target_hash != source_hash:
        raise RuntimeError("RAG snapshot readback fingerprint mismatch")
    with psycopg.connect(target_dsn, options="-c default_transaction_read_only=on") as target:
        counts = _counts(target)
    # Source is read again in a read-only transaction; this records unchanged content.
    source_after = source_repo.snapshot(dense=True)
    source_after_hash = _fingerprint(source_after)
    if source_after_hash != source_hash:
        raise RuntimeError("Source RAG data changed during the read-only copy")
    report = {
        "status": "copied_and_verified", "source_role": source_role,
        "source_database": conninfo_to_dict(source_dsn).get("dbname"),
        "target_database": target_name, "corpus_version": snapshot["corpus_version"],
        "snapshot_fingerprint": source_hash, "source_fingerprint_after": source_after_hash,
        "target_fingerprint": target_hash, "source_arms_equal": True,
        "target_read_only_probe_counts": counts, "table_names": list(RAG_TABLES),
        "dimension": config.embedding.dimension, "space_id": snapshot["space_id"],
        "model_revision": config.embedding.revision,
        "chunking": {"target_tokens": config.retrieval.child_target_tokens,
                     "overlap_tokens": config.retrieval.child_overlap_tokens},
        "privacy_scope": "rag.* only; no customer or evaluation rows read/copied",
        "restore_mode": "transactional, resumable, no embedding recomputation",
    }
    path = ROOT / "reports/eval" / run_id / "rag_snapshot_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _emit("snapshot_copy_complete", manifest=str(path.relative_to(ROOT)),
          fingerprint=target_hash, row_counts=counts)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-role", choices=("baseline", "full"), default="baseline")
    args = parser.parse_args()
    if not args.run_id.islower() or not args.run_id.replace("_", "").isalnum():
        raise ValueError("Invalid run ID")
    copy_snapshot(args.run_id, args.source_role)


if __name__ == "__main__":
    main()
