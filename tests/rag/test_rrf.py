"""Hand-built rank lists exercise fusion invariants, not measured quality."""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from src.rag.config import RagConfig, load_config
from src.rag.models import CorpusError
from src.rag.retrieval import fuse_rankings


def fixture():
    chunks = [
        {
            "chunk_id": c,
            "parent_chunk_id": c.split("#")[0],
            "source_path": "policy/unit.md",
            "source_hash": "a",
            "content_hash": "b",
        }
        for c in ("XX-01#c1", "XX-01#c2", "XX-02", "XX-03")
    ]
    dense = {"corpus_version": "v", "child_hits": [{**c, "score": 0.99} for c in chunks]}
    bm25 = {"corpus_version": "v", "hits": [{**chunks[3], "score": 12345}]}
    return chunks, dense, bm25


def test_rrf_deduplicates_before_rank_and_retains_component_scores():
    chunks, dense, bm25 = fixture()
    original = deepcopy((dense, bm25))
    r = fuse_rankings(
        dense, bm25, {"corpus_version": "v", "chunks": chunks}, k=30, lexical_weight=0.5
    )
    assert len(r["hits"]) == 3
    assert r["parent_component_ranks"]["XX-02"]["dense"] == 2
    assert r["hits"][0]["score"] == pytest.approx(1 / 33 + 0.5 / 31)
    assert (dense, bm25) == original
    assert r["component_rankings"]["bm25"][0]["score"] == 12345


def test_rrf_never_combines_corpora_or_forged_children():
    chunks, dense, bm25 = fixture()
    for changed in ("source_hash", "corpus_version"):
        bad = deepcopy(dense)
        if changed == "source_hash":
            bad["child_hits"][1][changed] = "fake"
        else:
            bad[changed] = "other"
        with pytest.raises(CorpusError):
            fuse_rankings(
                bad, bm25, {"corpus_version": "v", "chunks": chunks}, k=30, lexical_weight=0.5
            )


def test_hybrid_requires_explicit_config():
    raw = load_config().model_dump()
    raw["service"]["mode"] = "hybrid_rrf"
    with pytest.raises(ValidationError, match="HYBRID_MODE_MUST_BE_EXPLICIT"):
        RagConfig.model_validate(raw)
    raw["retrieval"]["hybrid"] = True
    assert RagConfig.model_validate(raw).retrieval.hybrid


def test_hybrid_dense_error_does_not_fall_back_to_lexical(monkeypatch):
    from types import SimpleNamespace

    from src.rag.ingest import DryRun
    from src.rag.service import SearchEngine

    raw = load_config().model_dump()
    raw["service"]["mode"] = "hybrid_rrf"
    raw["retrieval"]["hybrid"] = True
    compiler = DryRun(RagConfig.model_validate(raw))
    snapshot = compiler.database_snapshot()

    def broken_dense(*args, **kwargs):
        raise CorpusError("EMBEDDING_SPACE_MISMATCH")

    def forbidden_lexical(*args, **kwargs):
        pytest.fail("dense failure must not silently become BM25")

    monkeypatch.setattr("src.rag.lexical.BM25Snapshot.candidates", forbidden_lexical)
    engine = SearchEngine(
        SimpleNamespace(config=compiler.config, snapshot=lambda **kw: snapshot),
        compiler,
        SimpleNamespace(search=broken_dense),
    )
    from tests.rag.test_r4 import request

    with pytest.raises(CorpusError, match="EMBEDDING_SPACE_MISMATCH"):
        engine.search(request())
