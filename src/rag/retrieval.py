"""Exact PostgreSQL cosine ranking, with child audit and unique parent results."""

from __future__ import annotations

import math
from time import perf_counter

from src.memory.privacy import require_safe
from src.rag.config import digest
from src.rag.embeddings import Embedder, space_description
from src.rag.models import CorpusError
from src.rag.repository import RagRepository


def verify_model_roundtrip(repository: RagRepository, embedder: Embedder, version=None) -> dict:
    """Read-only recomputation in a new process; caller explicitly selects real provider."""
    started = perf_counter()
    snapshot = repository.snapshot(version, dense=True)
    config = repository.config
    if embedder.space_id != config.embedding.space_id or embedder.description != space_description(
        config
    ):
        raise CorpusError("EMBEDDING_SPACE_MISMATCH")
    inputs = [c["retrieval_text"] for c in snapshot["chunks"]]
    batch = embedder.embed_inputs(inputs)
    batch.validate(inputs, config)
    maximum = max(
        abs(a - b)
        for vector, stored in zip(batch.vectors, snapshot["embeddings"], strict=True)
        for a, b in zip(vector, stored["embedding"], strict=True)
    )
    if maximum > 1e-5:
        raise CorpusError("MODEL_DB_ROUNDTRIP_MISMATCH")
    return {
        "status": "ok",
        "corpus_version": snapshot["corpus_version"],
        "space_id": snapshot["space_id"],
        "dimension": config.embedding.dimension,
        "recomputed_inputs": len(inputs),
        "max_abs_difference": maximum,
        "stored_vector_hash": digest(snapshot["embeddings"]),
        "duration_ms": (perf_counter() - started) * 1000,
    }


class DenseRetriever:
    def __init__(self, repository: RagRepository, embedder: Embedder):
        self.repository, self.embedder = repository, embedder

    def search(
        self,
        query: str,
        top_k: int = 5,
        *,
        version: str | None = None,
        space_id: str | None = None,
        show_text: bool = False,
    ) -> dict:
        from pgvector import Vector

        if not 1 <= top_k <= 10:
            raise CorpusError("INVALID_TOP_K")
        if not query.strip():
            raise CorpusError("EMPTY_QUERY")
        require_safe([query])
        config = self.repository.config
        if (
            self.embedder.space_id != config.embedding.space_id
            or self.embedder.description != space_description(config)
        ):
            raise CorpusError("EMBEDDING_SPACE_MISMATCH")
        started = perf_counter()
        with self.repository.connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            if version is None:
                active = conn.execute(
                    "SELECT corpus_version FROM rag.active_corpus WHERE singleton"
                ).fetchone()
                if active is None:
                    raise CorpusError("NO_ACTIVE_CORPUS")
                version = active["corpus_version"]
            assert version is not None
            snapshot = self.repository._read(conn, version)
            if snapshot["status"] != "lexical_ready":
                raise CorpusError("CORPUS_NOT_LEXICAL_READY")
            dense = self.repository._read_dense(conn, snapshot, space_id)
            inputs = [config.embedding.query_prefix + query]
            encode_start = perf_counter()
            batch = self.embedder.embed_inputs(inputs)
            batch.validate(inputs, config)
            embedding_ms = (perf_counter() - encode_start) * 1000
            sql_start = perf_counter()
            # No ANN index. Rank every child, then deduplicate; no fixed shortlist can
            # starve unique-parent top-k. C collation makes ties deterministic across DBs.
            rows = conn.execute(
                "SELECT e.chunk_id,e.embedding <=> %s AS distance "
                "FROM rag.embeddings e WHERE e.corpus_version=%s AND e.space_id=%s "
                'ORDER BY distance,e.chunk_id COLLATE "C" LIMIT %s',
                (Vector(batch.vectors[0]), version, dense["space_id"], len(snapshot["chunks"])),
            ).fetchall()
            sql_ms = (perf_counter() - sql_start) * 1000
        if len(rows) != len(snapshot["chunks"]):
            raise CorpusError("INCOMPLETE_DENSE_SEARCH")
        chunks = {c["chunk_id"]: c for c in snapshot["chunks"]}
        hits, audit, parents = [], [], set()
        for rank, row in enumerate(rows, 1):
            distance = float(row["distance"])
            if not math.isfinite(distance):
                raise CorpusError("NONFINITE_DENSE_SCORE")
            chunk = chunks[row["chunk_id"]]
            hit = {
                k: chunk[k]
                for k in (
                    "chunk_id",
                    "parent_chunk_id",
                    "source_path",
                    "source_hash",
                    "content_hash",
                )
            } | {"rank": rank, "score": 1 - distance, "distance": distance}
            audit.append(hit.copy())
            if chunk["parent_chunk_id"] not in parents and len(hits) < top_k:
                parents.add(chunk["parent_chunk_id"])
                if show_text:
                    hit["retrieval_text"] = chunk["retrieval_text"]
                hits.append(hit)
        return {
            "backend": "postgresql_pgvector_exact_cosine",
            "corpus_version": version,
            "space_id": dense["space_id"],
            "dimension": config.embedding.dimension,
            "query_input_hash": batch.input_hashes[0],
            "lexical_ready": True,
            "dense_ready": True,
            "hits": hits,
            "child_hits": audit,
            "embedding_ms": embedding_ms,
            "sql_ms": sql_ms,
            "search_ms": (perf_counter() - started) * 1000,
            "policy_filter_applied": False,
            "answer_generated": False,
        }


def fuse_rankings(dense, lexical, snapshot, *, k, lexical_weight):
    """RRF on unique-parent ranks; retain both unchanged component audits.

    Called only in explicit hybrid trials. No fallback, new embedder or ANN.
    Dense's first child represents each parent; source siblings remain available
    to policy selection. Component scores never share a numerical scale.
    """
    version = snapshot["corpus_version"]
    if dense["corpus_version"] != version or lexical["corpus_version"] != version:
        raise CorpusError("SERVICE_RANKING_VERSION_MISMATCH")
    rows = {r["chunk_id"]: r for r in snapshot["chunks"]}
    scores, representatives, positions = {}, {}, {}
    components = {"dense": dense["child_hits"], "bm25": lexical["hits"]}
    for name, hits in components.items():
        seen = set()
        for hit in hits:
            row = rows.get(hit["chunk_id"])
            if row is None or any(
                hit[x] != row[x]
                for x in ("parent_chunk_id", "source_path", "source_hash", "content_hash")
            ):
                raise CorpusError("SERVICE_FORGED_CANDIDATE")
            parent = hit["parent_chunk_id"]
            if parent in seen:
                continue
            seen.add(parent)
            rank = len(seen)
            scores[parent] = scores.get(parent, 0.0) + (
                1.0 if name == "dense" else lexical_weight
            ) / (k + rank)
            representatives.setdefault(parent, hit)
            positions.setdefault(parent, {})[name] = rank
    hits = []
    for rank, parent in enumerate(sorted(scores, key=lambda p: (-scores[p], p)), 1):
        hit = {
            x: representatives[parent][x]
            for x in ("chunk_id", "parent_chunk_id", "source_path", "source_hash", "content_hash")
        }
        hits.append({**hit, "score": scores[parent], "rank": rank})
    return {
        "backend": "postgresql_exact_dense_bm25_rrf",
        "corpus_version": version,
        "hits": hits,
        "component_rankings": components,
        "parent_component_ranks": positions,
        "rrf": {"k": k, "dense_weight": 1.0, "lexical_weight": lexical_weight},
    }
