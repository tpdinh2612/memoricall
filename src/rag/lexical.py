"""BM25Okapi over a verified PostgreSQL snapshot, with no QA or model input."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

from src.rag.config import digest
from src.rag.models import CorpusError

TOKEN_PATTERN = r"[^\W_]+(?:[-./][^\W_]+)*"


def tokenize(text: str) -> list[str]:
    """Vietnamese syllables; preserve SKU, numeric and date punctuation, no stemming."""
    return re.findall(TOKEN_PATTERN, unicodedata.normalize("NFC", text).lower())


def lexical_config() -> dict:
    return {
        "algorithm": "rank_bm25.BM25Okapi",
        "package_version": "0.2.2",
        "k1": 1.5,
        "b": 0.75,
        "epsilon": 0.25,
        "tokenizer_revision": "vi-nfc-lower-syllable/1",
        "token_pattern": TOKEN_PATTERN,
        "unicode_version": unicodedata.unidata_version,
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


class BM25Snapshot:
    def __init__(self, snapshot: dict):
        from importlib.metadata import version

        from rank_bm25 import BM25Okapi

        self.snapshot = snapshot
        self.config = lexical_config()
        if version("rank-bm25") != self.config["package_version"]:
            raise CorpusError("LEXICAL_PACKAGE_VERSION_MISMATCH")
        if snapshot["lexical_config"] != self.config:
            raise CorpusError("LEXICAL_CONFIG_MISMATCH_REINGEST_REQUIRED")
        self.cache_key = (snapshot["corpus_version"], digest(self.config))
        self.rows = snapshot["chunks"]
        if not self.rows:
            raise CorpusError("EMPTY_LEXICAL_CORPUS")
        self.index = BM25Okapi(
            [tokenize(c["retrieval_text"]) for c in self.rows],
            k1=self.config["k1"],
            b=self.config["b"],
            epsilon=self.config["epsilon"],
        )

    def search(self, query: str, top_k: int = 5) -> dict:
        if not 1 <= top_k <= 10:
            raise CorpusError("INVALID_TOP_K")
        result = self.candidates(query)
        result["hits"] = result["hits"][:top_k]
        return result

    def candidates(self, query: str) -> dict:
        """Full original ranking for R4 candidate replenishment; no second retriever."""
        from time import perf_counter

        from src.memory.privacy import require_safe

        require_safe([query])
        started = perf_counter()
        scores = self.index.get_scores(tokenize(query))
        ranked = sorted(
            zip(self.rows, scores, strict=True), key=lambda x: (-x[1], x[0]["chunk_id"])
        )
        hits, parents = [], set()
        for row, score in ranked:
            if score <= 0 or row["parent_chunk_id"] in parents:
                continue
            parents.add(row["parent_chunk_id"])
            hits.append(
                {
                    k: row[k]
                    for k in (
                        "chunk_id",
                        "parent_chunk_id",
                        "source_path",
                        "source_hash",
                        "content_hash",
                    )
                }
                | {"score": float(score)}
            )
        return {
            "backend": "postgresql_snapshot_bm25",
            "corpus_version": self.cache_key[0],
            "lexical_config_hash": self.cache_key[1],
            "lexical_ready": True,
            "dense_ready": False,
            "hits": hits,
            "search_ms": (perf_counter() - started) * 1000,
            "policy_filter_applied": False,
            "answer_generated": False,
        }
