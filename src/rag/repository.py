"""Transactional, version-isolated lexical snapshots. Never writes Memory data."""

from __future__ import annotations

import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.memory.privacy import require_safe
from src.rag.config import RagConfig, digest
from src.rag.models import CorpusError


def database_url(config: RagConfig) -> str:
    value = os.environ.get(config.database.dsn_env) or os.environ.get(config.database.fallback_env)
    if not value:
        raise CorpusError("DATABASE_UNCONFIGURED")
    return value


def validate_snapshot(snapshot: dict) -> None:
    manifest = snapshot["manifest"]
    identity = {
        k: v
        for k, v in manifest.items()
        if k
        not in ("manifest_hash", "corpus_version", "counts", "disclosures", "tokens", "diagnostics")
    }
    if digest(identity) != snapshot["corpus_version"] or manifest["manifest_hash"] != digest(
        identity
    ):
        raise CorpusError("MANIFEST_HASH_MISMATCH")
    if manifest["corpus_version"] != snapshot["corpus_version"]:
        raise CorpusError("CORPUS_VERSION_MISMATCH")
    if digest(snapshot["lexical_config"]) != snapshot["lexical_config_hash"]:
        raise CorpusError("LEXICAL_CONFIG_HASH_MISMATCH")
    docs = [
        {"source_path": k, "source_hash": v} for k, v in sorted(manifest["source_files"].items())
    ]
    if snapshot["documents"] != docs:
        raise CorpusError("DOCUMENT_SNAPSHOT_MISMATCH")
    expected = {c["chunk_id"]: c for c in manifest["chunks"]}
    parents = {p["parent_chunk_id"]: p for p in manifest["parents"]}
    chunks = snapshot["chunks"]
    if (
        not chunks
        or len(chunks) != len(expected)
        or {c["chunk_id"] for c in chunks} != set(expected)
    ):
        raise CorpusError("INCOMPLETE_CHUNK_SNAPSHOT")
    for row in chunks:
        claimed = expected[row["chunk_id"]]
        parent = parents[claimed["parent_chunk_id"]]
        for key in (
            "parent_chunk_id",
            "ordinal",
            "content_hash",
            "projection_hash",
            "token_count",
            "source_spans",
        ):
            if row[key] != claimed[key]:
                raise CorpusError("CHUNK_SNAPSHOT_MISMATCH")
        if row["metadata"] != parent["metadata"] or any(
            row[k] != parent["span"][k] for k in ("source_path", "source_hash")
        ):
            raise CorpusError("CHUNK_PROVENANCE_MISMATCH")
        if (
            digest(row["retrieval_text"]) != row["content_hash"]
            or row["metadata"]["disclosure"]
            not in ("public", "policy_projection", "restock_projection")
            or not 1 <= row["token_count"] <= manifest["tokens"]["hard_limit"]
        ):
            raise CorpusError("UNSAFE_OR_CORRUPT_CHUNK")
        require_safe([row["retrieval_text"]])


class RagRepository:
    def __init__(self, dsn: str, config: RagConfig):
        self.dsn, self.config = dsn, config

    def connect(self):
        return psycopg.Connection[dict].connect(
            self.dsn,
            row_factory=dict_row,
            connect_timeout=self.config.database.connect_timeout_seconds,
            options=f"-c statement_timeout={self.config.database.statement_timeout_ms}",
        )

    def _read(self, conn, version: str) -> dict:
        row = conn.execute(
            "SELECT corpus_version,manifest,lexical_config,lexical_config_hash,status "
            "FROM rag.corpora WHERE corpus_version=%s",
            (version,),
        ).fetchone()
        if row is None:
            raise CorpusError("CORPUS_NOT_FOUND")
        row["documents"] = conn.execute(
            "SELECT source_path,source_hash FROM rag.documents "
            "WHERE corpus_version=%s ORDER BY source_path",
            (version,),
        ).fetchall()
        row["chunks"] = conn.execute(
            "SELECT chunk_id,parent_chunk_id,ordinal,source_path,source_hash,retrieval_text,"
            "content_hash,projection_hash,token_count,metadata,source_spans "
            "FROM rag.chunks WHERE corpus_version=%s ORDER BY chunk_id",
            (version,),
        ).fetchall()
        # Database collation can order Vietnamese paths differently from Python Unicode order.
        row["documents"].sort(key=lambda r: r["source_path"])
        row["chunks"].sort(key=lambda r: r["chunk_id"])
        validate_snapshot(row)
        return row

    def snapshot(self, version: str | None = None, *, dense: bool = False) -> dict:
        if dense:
            raise CorpusError("DENSE_NOT_READY_R2")
        with self.connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            if version is None:
                active = conn.execute(
                    "SELECT corpus_version FROM rag.active_corpus WHERE singleton"
                ).fetchone()
                if active is None:
                    raise CorpusError("NO_ACTIVE_CORPUS")
                version = active["corpus_version"]
            assert version is not None
            result = self._read(conn, version)
            if result["status"] != "lexical_ready":
                raise CorpusError("CORPUS_NOT_LEXICAL_READY")
            return result

    def ingest(self, run) -> dict:
        from src.rag.ingest import DryRun

        if not isinstance(run, DryRun):
            raise CorpusError("INGEST_REQUIRES_SOURCE_COMPILER")
        # Only the R1 compiler can supply content. Revalidate from source before any writes.
        snapshot = run.database_snapshot()
        validate_snapshot(snapshot)
        version = snapshot["corpus_version"]
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(16002002)")
            exists = conn.execute(
                "SELECT status FROM rag.corpora WHERE corpus_version=%s", (version,)
            ).fetchone()
            if exists:
                stored = self._read(conn, version)
                if stored != snapshot | {"status": "lexical_ready"}:
                    raise CorpusError("EXISTING_CORPUS_MISMATCH")
            else:
                conn.execute(
                    "INSERT INTO rag.corpora(corpus_version,manifest_hash,manifest,lexical_config,"
                    "lexical_config_hash,status) VALUES (%s,%s,%s,%s,%s,'staging')",
                    (
                        version,
                        version,
                        Jsonb(snapshot["manifest"]),
                        Jsonb(snapshot["lexical_config"]),
                        snapshot["lexical_config_hash"],
                    ),
                )
                for row in snapshot["documents"]:
                    conn.execute(
                        "INSERT INTO rag.documents VALUES (%s,%s,%s)",
                        (version, row["source_path"], row["source_hash"]),
                    )
                for row in snapshot["chunks"]:
                    conn.execute(
                        "INSERT INTO rag.chunks(corpus_version,chunk_id,parent_chunk_id,ordinal,"
                        "source_path,source_hash,retrieval_text,content_hash,projection_hash,"
                        "token_count,metadata,source_spans) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            version,
                            row["chunk_id"],
                            row["parent_chunk_id"],
                            row["ordinal"],
                            row["source_path"],
                            row["source_hash"],
                            row["retrieval_text"],
                            row["content_hash"],
                            row["projection_hash"],
                            row["token_count"],
                            Jsonb(row["metadata"]),
                            Jsonb(row["source_spans"]),
                        ),
                    )
                if self._read(conn, version) != snapshot | {"status": "staging"}:
                    raise CorpusError("STAGING_READBACK_MISMATCH")
            # Final source/config/permission/budget check, inside transaction; any error rolls back.
            run.verify_sources()
            conn.execute(
                "UPDATE rag.corpora SET status='lexical_ready' WHERE corpus_version=%s", (version,)
            )
            conn.execute(
                "INSERT INTO rag.active_corpus(singleton,corpus_version) VALUES (true,%s) "
                "ON CONFLICT (singleton) DO UPDATE SET corpus_version=EXCLUDED.corpus_version",
                (version,),
            )
        return {
            "status": "duplicate" if exists else "imported",
            "corpus_version": version,
            "documents": len(snapshot["documents"]),
            "chunks": len(snapshot["chunks"]),
            "lexical_ready": True,
            "dense_ready": False,
            "lexical_config_hash": snapshot["lexical_config_hash"],
        }
