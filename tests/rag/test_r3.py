"""Fake embedder unit/DB mechanics only. Real-model acceptance is rag_r3_demo.py."""

import hashlib
import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from scripts.rag_cli import main
from src.memory.database import migrate
from src.rag.config import ROOT, digest, load_config
from src.rag.embeddings import EmbeddingBatch, LocalEmbedder, space_description, validate_vector
from src.rag.ingest import DryRun
from src.rag.models import CorpusError
from src.rag.repository import RagRepository
from src.rag.retrieval import DenseRetriever


class FakeEmbedder:
    """Deliberately synthetic basis vectors; never evidence for semantic quality."""

    def __init__(self):
        self.config = load_config()
        self.space_id = self.config.embedding.space_id
        self.description = space_description(self.config)
        self.calls = 0

    def embed_inputs(self, inputs):
        self.calls += 1
        vectors = []
        for text in inputs:
            vector = [0.0] * 384
            vector[0 if text.startswith("query: ") else int(digest(text), 16) % 3] = 1.0
            vectors.append(vector)
        return EmbeddingBatch(self.space_id, [digest(t) for t in inputs], vectors)


@pytest.fixture(scope="module")
def compiled_r3():
    return DryRun(load_config())


@pytest.fixture
def dense_repo(request):
    admin = os.environ.get("RAG_TEST_ADMIN_URL")
    if not admin:
        pytest.skip("Requires RAG_TEST_ADMIN_URL; fake vectors only in UUID-owned DB")
    name = "test_rag_r3_" + uuid4().hex
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    dsn = make_conninfo(admin, dbname=name)
    try:
        if getattr(request, "param", True):
            migrate(dsn)
        yield RagRepository(dsn, load_config())
    finally:
        assert name.startswith("test_rag_r3_") and len(name) == len("test_rag_r3_") + 32
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.mark.parametrize(
    "vector,code",
    [
        ([1, 0], "DIMENSION"),
        ([0] * 384, "ZERO"),
        ([float("nan")] * 384, "NONFINITE"),
        ([float("inf")] * 384, "NONFINITE"),
        ([2] * 384, "NOT_NORMALIZED"),
    ],
)
def test_python_vector_rejection(vector, code):
    with pytest.raises(CorpusError, match=code):
        validate_vector(vector, 384)


def test_batch_rejects_space_input_and_shape():
    cfg = load_config()
    good = FakeEmbedder().embed_inputs(["query: public unit input"])
    good.validate(["query: public unit input"], cfg)
    for batch, code in [
        (replace(good, space_id="f" * 64), "SPACE"),
        (replace(good, input_hashes=["0" * 64]), "INPUT"),
        (replace(good, vectors=[]), "INPUT"),
        (replace(good, vectors=[[1, 0]]), "DIMENSION"),
    ]:
        with pytest.raises(CorpusError, match=code):
            batch.validate(["query: public unit input"], cfg)


def test_import_and_constructor_lazy_in_fresh_process():
    code = (
        "import sys; from src.rag.embeddings import LocalEmbedder; "
        "from src.rag.config import load_config; LocalEmbedder(load_config()); "
        "assert not {'torch','transformers'} & set(sys.modules)"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True)
    assert proc.returncode == 0, proc.stderr


def test_missing_model_is_error_without_download(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    with pytest.raises(CorpusError, match="PINNED_MODEL_CACHE_MISSING"):
        LocalEmbedder(load_config()).embed_inputs(["query: public test"])
    assert not list(tmp_path.iterdir())


def test_corrupt_cache_or_missing_prefix_fails_before_model_import(monkeypatch, tmp_path):
    cfg = load_config()
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    snapshot = (
        tmp_path / "models--intfloat--multilingual-e5-small" / "snapshots" / cfg.embedding.revision
    )
    snapshot.mkdir(parents=True)
    (snapshot / "config.json").write_text("corrupt unit fixture", encoding="utf-8")
    with pytest.raises(CorpusError, match="CACHE_HASH_MISMATCH"):
        LocalEmbedder(cfg).embed_inputs(["query: public unit text"])
    with pytest.raises(CorpusError, match="PREFIX_REQUIRED"):
        LocalEmbedder(cfg).embed_inputs(["public unit text without prefix"])


def test_dense_dry_run_never_connects_or_loads_model(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("dry-run attempted DB/model access")

    monkeypatch.setattr(RagRepository, "connect", forbidden)
    monkeypatch.setattr(LocalEmbedder, "_load", forbidden)
    assert main(["ingest", "--dense", "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["diagnostics"]["model_forward_used"] is False


def test_exact_roundtrip_unique_parent_and_no_reload(dense_repo, compiled_r3):
    fake = FakeEmbedder()
    result = dense_repo.ingest(compiled_r3, embedder=fake)
    assert result["dense_ready"] and fake.calls == 1
    assert dense_repo.ingest(compiled_r3, embedder=fake)["status"] == "duplicate"
    assert fake.calls == 1
    snapshot = dense_repo.snapshot(dense=True)
    # New repository/connection reads persisted values, no model forward.
    assert RagRepository(dense_repo.dsn, load_config()).snapshot(dense=True) == snapshot
    search = DenseRetriever(dense_repo, fake).search("public fake vector query", 10)
    assert len(search["hits"]) == len({h["parent_chunk_id"] for h in search["hits"]}) == 10
    expected = sorted(snapshot["embeddings"], key=lambda r: (-r["embedding"][0], r["chunk_id"]))
    assert [r["chunk_id"] for r in search["child_hits"]] == [r["chunk_id"] for r in expected]
    assert len(search["child_hits"]) == len(snapshot["chunks"])
    assert all(h["distance"] == 1 - h["score"] for h in search["child_hits"])
    with pytest.raises(CorpusError, match="SPACE_MISMATCH"):
        DenseRetriever(dense_repo, fake).search("test", space_id="f" * 64)
    assert fake.calls == 2  # Mismatch rejected before encode.
    # SQL injection strings remain bound values, never SQL.
    with pytest.raises(CorpusError, match="CORPUS_NOT_FOUND"):
        DenseRetriever(dense_repo, fake).search("test", version="'; DROP SCHEMA rag; --")


def test_known_cosine_nontrivial_vectors_and_child_audit(dense_repo, compiled_r3):
    fake = FakeEmbedder()
    dense_repo.ingest(compiled_r3, embedder=fake)
    snapshot = dense_repo.snapshot(dense=True)
    chunks = snapshot["chunks"]
    # All vectors belong to this isolated fake corpus. Values make an exact known cosine.
    with dense_repo.connect() as conn:
        register_vector(conn)
        for i, c in enumerate(chunks):
            angle = (i + 1) / (len(chunks) + 1) * math.pi
            v = [math.cos(angle), math.sin(angle)] + [0.0] * 382
            conn.execute(
                "UPDATE rag.embeddings SET embedding=%s WHERE corpus_version=%s AND chunk_id=%s",
                (Vector(v), snapshot["corpus_version"], c["chunk_id"]),
            )
    result = DenseRetriever(dense_repo, fake).search("known cosine", 5)
    assert result["child_hits"][0]["chunk_id"] == chunks[0]["chunk_id"]
    assert result["child_hits"][0]["score"] == pytest.approx(
        math.cos(math.pi / (len(chunks) + 1)), abs=1e-6
    )
    assert len(result["hits"]) == 5


@pytest.mark.parametrize("failure", ["dimension", "space", "input", "provider"])
def test_failed_dense_keeps_lexical_active_no_partial_vectors(dense_repo, compiled_r3, failure):
    dense_repo.ingest(compiled_r3)
    before = dense_repo.snapshot()

    class Broken(FakeEmbedder):
        def embed_inputs(self, inputs):
            if failure == "provider":
                raise RuntimeError("synthetic provider error")
            batch = super().embed_inputs(inputs)
            if failure == "dimension":
                return replace(batch, vectors=[[1.0]] * len(inputs))
            if failure == "space":
                return replace(batch, space_id="f" * 64)
            return replace(batch, input_hashes=["f" * 64] * len(inputs))

    with pytest.raises((CorpusError, RuntimeError)):
        dense_repo.ingest(compiled_r3, embedder=Broken())
    assert dense_repo.snapshot() == before
    with pytest.raises(CorpusError, match="DENSE_NOT_READY"):
        DenseRetriever(dense_repo, FakeEmbedder()).search("no fallback")
    with dense_repo.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM rag.embeddings").fetchone()["n"] == 0


@pytest.mark.parametrize("bad", ["dimension", "zero", "nan", "inf", "space", "hash"])
def test_database_rejects_invalid_vectors_or_space(dense_repo, compiled_r3, bad):
    dense_repo.ingest(compiled_r3, embedder=FakeEmbedder())
    snap = dense_repo.snapshot(dense=True)
    row = snap["embeddings"][0]
    with pytest.raises(psycopg.Error):
        with dense_repo.connect() as conn:
            register_vector(conn)
            if bad == "space":
                cfg = space_description(load_config())
                conn.execute(
                    "INSERT INTO rag.embedding_spaces VALUES (%s,384,%s,%s)",
                    ("f" * 64, Jsonb(cfg), digest(cfg)),
                )
                conn.execute(
                    "UPDATE rag.embeddings SET space_id=%s WHERE corpus_version=%s",
                    ("f" * 64, snap["corpus_version"]),
                )
            elif bad == "hash":
                conn.execute("UPDATE rag.embeddings SET embedding_input_hash=%s", ("f" * 64,))
            else:
                v = {
                    "dimension": [1, 0],
                    "zero": [0] * 384,
                    "nan": [float("nan")] * 384,
                    "inf": [float("inf")] * 384,
                }[bad]
                conn.execute(
                    "UPDATE rag.embeddings SET embedding=%s WHERE corpus_version=%s "
                    "AND chunk_id=%s",
                    (Vector(v), snap["corpus_version"], row["chunk_id"]),
                )
    assert dense_repo.snapshot(dense=True) == snap


def test_partial_vectors_or_space_config_tampering_fail_closed(dense_repo, compiled_r3):
    dense_repo.ingest(compiled_r3, embedder=FakeEmbedder())
    snap = dense_repo.snapshot(dense=True)
    with dense_repo.connect() as conn:
        conn.execute(
            "DELETE FROM rag.embeddings WHERE corpus_version=%s AND chunk_id=%s",
            (snap["corpus_version"], snap["embeddings"][0]["chunk_id"]),
        )
    with pytest.raises(CorpusError, match="INCOMPLETE_EMBEDDINGS"):
        DenseRetriever(dense_repo, FakeEmbedder()).search("must fail")
    with pytest.raises(psycopg.errors.RaiseException, match="INCOMPLETE_EMBEDDINGS"):
        with dense_repo.connect() as conn:
            conn.execute("UPDATE rag.dense_corpora SET input_set_hash=%s", ("f" * 64,))
    with dense_repo.connect() as conn:
        conn.execute("UPDATE rag.embedding_spaces SET encoding_config_hash=%s", ("f" * 64,))
    with pytest.raises(CorpusError, match="SPACE_CONFIG_MISMATCH"):
        dense_repo.snapshot(dense=True)


@pytest.mark.parametrize("dense_repo", [False], indirect=True)
def test_upgrade_0004_preserves_lexical_snapshot_and_memory(dense_repo, compiled_r3):
    from scripts.rag_r2_demo import memory_fingerprint

    with dense_repo.connect() as conn:
        for path in sorted((ROOT / "migrations").glob("000[1-4]_*.sql")):
            conn.execute(path.read_text("utf-8"))
        conn.execute(
            "CREATE TABLE memory.schema_migrations(version text PRIMARY KEY,sha256 text NOT NULL)"
        )
        for path in sorted((ROOT / "migrations").glob("000[1-4]_*.sql")):
            conn.execute(
                "INSERT INTO memory.schema_migrations VALUES (%s,%s)",
                (path.name[:4], hashlib.sha256(path.read_text("utf-8").encode()).hexdigest()),
            )
        conn.execute(
            "INSERT INTO memory.namespaces VALUES (%s,'r3-upgrade','full','r3')", (uuid4(),)
        )
    dense_repo.ingest(compiled_r3)  # R3 retains the lexical path before migration 0005.
    before = dense_repo.snapshot()
    memory = memory_fingerprint(dense_repo.dsn)
    with pytest.raises(CorpusError, match="DENSE_SCHEMA_NOT_MIGRATED"):
        dense_repo.snapshot(dense=True)
    migrate(dense_repo.dsn)
    migrate(dense_repo.dsn)
    assert dense_repo.snapshot() == before
    assert memory_fingerprint(dense_repo.dsn) == memory
    dense_repo.ingest(compiled_r3, embedder=FakeEmbedder())
    assert dense_repo.snapshot(dense=True)["dense_ready"]


def test_empty_db_rejects_dense_before_model(dense_repo):
    fake = FakeEmbedder()
    with pytest.raises(CorpusError, match="NO_ACTIVE_CORPUS"):
        DenseRetriever(dense_repo, fake).search("empty db must fail")
    assert fake.calls == 0
