"""R2 unit and opt-in real PostgreSQL tests; owns only UUID disposable databases."""

import hashlib
import json
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.rag_cli import main
from src.memory.database import migrate
from src.rag.config import ROOT, digest, load_config
from src.rag.ingest import DryRun
from src.rag.lexical import BM25Snapshot, lexical_config, tokenize
from src.rag.models import CorpusError
from src.rag.repository import RagRepository, validate_snapshot


@pytest.fixture(scope="module")
def compiled():
    return DryRun(load_config())


@pytest.fixture(scope="module")
def payload(compiled):
    return compiled.database_snapshot()


@pytest.fixture
def owned_database():
    admin_url = os.environ.get("RAG_TEST_ADMIN_URL")
    if not admin_url:
        pytest.skip("Set RAG_TEST_ADMIN_URL; tests create and drop only UUID databases they own")
    name = "test_rag_r2_" + uuid4().hex
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield make_conninfo(admin_url, dbname=name)
    finally:
        assert name.startswith("test_rag_r2_") and len(name) == len("test_rag_r2_") + 32
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def repo(owned_database):
    migrate(owned_database)
    with psycopg.connect(owned_database) as conn:
        conn.execute("INSERT INTO memory.namespaces VALUES (%s,'r2-owned','full','r2')", (uuid4(),))
    return RagRepository(owned_database, load_config())


def memory_fingerprint(dsn):
    # Only hashes/counts leave this helper, including for a nonempty live Memory DB.
    with psycopg.connect(dsn, options="-c default_transaction_read_only=on") as conn:
        tables = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='memory' "
            "AND tablename <> 'schema_migrations' ORDER BY tablename"
        ).fetchall()
        return {
            name: conn.execute(
                sql.SQL(
                    "SELECT count(*),md5(COALESCE(string_agg(r,'|' ORDER BY r),'')) "
                    "FROM (SELECT to_jsonb(t)::text AS r FROM {} t) q"
                ).format(sql.Identifier("memory", name))
            ).fetchone()
            for (name,) in tables
        }


def test_tokenizer_preserves_vietnamese_sku_numbers():
    assert tokenize("ĐỔI si\u0301ze SP-AIR-01 10.000.000 01/10/2026") == [
        "đổi",
        "síze",
        "sp-air-01",
        "10.000.000",
        "01/10/2026",
    ]
    assert digest(lexical_config()) == digest(lexical_config())


def test_safe_payload_and_bm25(payload):
    validate_snapshot(payload)
    assert len(payload["chunks"]) == payload["manifest"]["counts"]["retrieval_chunks"]
    assert not any(c["parent_chunk_id"] in ("NB-01", "NB-03", "NB-04") for c in payload["chunks"])
    query = BM25Snapshot(payload)
    hits = query.search("đổi size lần đầu")["hits"]
    assert hits and hits[0]["score"] > 0
    assert len({c["parent_chunk_id"] for c in hits}) == len(hits)
    assert query.search("zzzzunknownzzzz")["hits"] == []
    altered = deepcopy(payload)
    altered["lexical_config"]["k1"] = 7
    with pytest.raises(CorpusError, match="LEXICAL_CONFIG_MISMATCH"):
        BM25Snapshot(altered)


@pytest.mark.parametrize("mutation", ["text", "metadata", "missing", "hash", "documents"])
def test_snapshot_tampering_rejected(payload, mutation):
    data = deepcopy(payload)
    if mutation == "text":
        data["chunks"][0]["retrieval_text"] += " forged"
    elif mutation == "metadata":
        data["chunks"][0]["metadata"]["disclosure"] = "restricted"
    elif mutation == "missing":
        data["chunks"].pop()
    elif mutation == "documents":
        data["documents"].pop()
    else:
        data["manifest"]["chunks"][0]["content_hash"] = "0" * 64
    with pytest.raises(CorpusError):
        validate_snapshot(data)


def test_dry_run_never_connects(monkeypatch, tmp_path, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("dry-run attempted a database connection")

    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(RagRepository, "connect", forbidden)
    monkeypatch.setenv("RAG_DATABASE_URL", "invalid://must-not-be-read")
    assert main(["ingest", "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["diagnostics"]["database_used"] is False


def test_select_parameters_are_bound(payload):
    # Fake cursor checks SQL construction only, separate from real DB tests below.
    injected = "'; DROP SCHEMA rag CASCADE; --"
    seen = []

    class Cursor:
        def __init__(self, query):
            self.query = query

        def fetchone(self):
            return {
                k: deepcopy(payload[k])
                for k in ("corpus_version", "manifest", "lexical_config", "lexical_config_hash")
            } | {"status": "lexical_ready"}

        def fetchall(self):
            key = "documents" if "rag.documents" in self.query else "chunks"
            return deepcopy(payload[key])

    class Connection:
        def execute(self, query, params):
            seen.append((query, params))
            return Cursor(query)

    RagRepository("unused", load_config())._read(Connection(), injected)
    assert len(seen) == 3
    assert all(injected not in query and params == (injected,) for query, params in seen)


@pytest.mark.parametrize("upgrade", [False, True], ids=["clean", "upgrade-0003"])
def test_migration_clean_upgrade(owned_database, upgrade):
    baseline = json.loads((ROOT / "artifacts/rag/r0-20261103/baseline.json").read_text())
    if upgrade:
        with psycopg.connect(owned_database) as conn:
            for name, checksum in baseline["migration_files"].items():
                data = (ROOT / name).read_text("utf-8").encode()
                assert hashlib.sha256(data).hexdigest() == checksum
                conn.execute(data)
            conn.execute(
                "CREATE TABLE memory.schema_migrations"
                "(version text PRIMARY KEY,sha256 text NOT NULL)"
            )
            for name, checksum in baseline["migration_files"].items():
                conn.execute(
                    "INSERT INTO memory.schema_migrations VALUES (%s,%s)",
                    (Path(name).name[:4], checksum),
                )
            # Nonempty sentinel: upgrade must preserve existing Memory data.
            conn.execute(
                "INSERT INTO memory.namespaces VALUES (%s,'r2-test','full','r2')", (uuid4(),)
            )
    before = memory_fingerprint(owned_database)
    migrate(owned_database)
    migrate(owned_database)
    after = memory_fingerprint(owned_database)
    if upgrade:
        assert before == after
    with psycopg.connect(owned_database) as conn:
        rows = dict(conn.execute("SELECT version,sha256 FROM memory.schema_migrations").fetchall())
        assert rows == {
            p.name[:4]: hashlib.sha256(p.read_text("utf-8").encode()).hexdigest()
            for p in (ROOT / "migrations").glob("[0-9][0-9][0-9][0-9]_*.sql")
        }
        for name, checksum in baseline["migration_files"].items():
            assert rows[Path(name).name[:4]] == checksum
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO rag.corpora VALUES (%s,%s,'{}','{}','x','wrong',now())",
                ("a" * 64, "a" * 64),
            )


def synthetic_run(root, files):
    policy = root / "policy"
    policy.mkdir(exist_ok=True)
    for old in policy.glob("*.md"):
        old.unlink()  # Only this test's tmp_path synthetic sources.
    docs = {}
    for key, body in files.items():
        path = policy / f"{key}.md"
        path.write_text(f"# Public test\n\n## [{key}] Test\n{body}\n", encoding="utf-8")
        docs[f"policy/{key}.md"] = {
            "source_hash": hashlib.sha256(path.read_bytes()).hexdigest(),
            "family": "synthetic",
            "disclosure": "public",
            "policy_version": None,
        }
    metadata = root / "metadata.json"
    metadata.write_text(
        json.dumps({"revision": "r2-test/1", "parents": {}, "projections": {}, "documents": docs}),
        encoding="utf-8",
    )
    return DryRun(load_config(), root=root, metadata_path=metadata)


def test_reingest_versions_deletion_rollback_restart_and_memory(
    repo, compiled, tmp_path, monkeypatch
):
    before = memory_fingerprint(repo.dsn)
    first = repo.ingest(compiled)
    assert first["status"] == "imported"
    assert repo.ingest(compiled)["status"] == "duplicate"
    original = repo.snapshot()
    assert original["corpus_version"] == first["corpus_version"]
    one = synthetic_run(tmp_path, {"XX-01": "Đổi size lần đầu", "YY-01": "Nguồn sẽ xóa"})
    second = repo.ingest(one)
    two = synthetic_run(tmp_path, {"XX-01": "Nội dung mới với quote ' và %s; DROP SCHEMA rag;"})
    third = repo.ingest(two)
    assert len({first["corpus_version"], second["corpus_version"], third["corpus_version"]}) == 3
    assert len(repo.snapshot(second["corpus_version"])["documents"]) == 2
    assert len(repo.snapshot()["documents"]) == 1
    assert repo.snapshot(first["corpus_version"]) == original
    assert BM25Snapshot(repo.snapshot(first["corpus_version"])).search("đổi size")["hits"]
    # Inject failure AFTER inserts and successful staging readback, before activate.
    failed = synthetic_run(tmp_path, {"ZZ-01": "failed staging corpus"})
    failed_version = failed.manifest()["corpus_version"]

    def fail_final_source_check():
        raise CorpusError("INJECTED_SOURCE_CHANGE")

    original_read = repo._read

    def read_then_fail(conn, version):
        result = original_read(conn, version)
        assert result["status"] == "staging"
        monkeypatch.setattr(failed, "verify_sources", fail_final_source_check)
        return result

    with monkeypatch.context() as scoped:
        scoped.setattr(repo, "_read", read_then_fail)
        with pytest.raises(CorpusError, match="INJECTED_SOURCE_CHANGE"):
            repo.ingest(failed)
    assert repo.snapshot()["corpus_version"] == third["corpus_version"]
    with repo.connect() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM rag.corpora WHERE corpus_version=%s", (failed_version,)
            ).fetchone()["n"]
            == 0
        )
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM rag.chunks WHERE corpus_version=%s", (failed_version,)
            ).fetchone()["n"]
            == 0
        )
    with pytest.raises(CorpusError, match="CORPUS_NOT_FOUND"):
        repo.snapshot("'; DROP SCHEMA rag CASCADE; --")
    with pytest.raises(CorpusError, match="DENSE_NOT_READY"):
        repo.snapshot(dense=True)
    env = os.environ | {"RAG_DATABASE_URL": repo.dsn, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/rag_cli.py"),
            "query",
            "đổi size lần đầu",
            "--corpus-version",
            first["corpus_version"],
        ],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    restarted = json.loads(result.stdout)
    assert restarted["hits"] == BM25Snapshot(original).search("đổi size lần đầu")["hits"]
    assert before == memory_fingerprint(repo.dsn)


def test_source_drift_fails_before_writes(repo, tmp_path):
    run = synthetic_run(tmp_path, {"XX-01": "Original public source"})
    (tmp_path / "policy/XX-01.md").write_text("changed", encoding="utf-8")
    with pytest.raises(CorpusError):
        repo.ingest(run)
    with repo.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM rag.corpora").fetchone()["n"] == 0


def test_database_rejects_staging_activation(repo, compiled):
    repo.ingest(compiled)
    version = "f" * 64
    with repo.connect() as conn:
        conn.execute(
            "INSERT INTO rag.corpora VALUES (%s,%s,'{}','{}','x','staging',now())",
            (version, version),
        )
    with pytest.raises(psycopg.errors.RaiseException, match="NOT_LEXICAL_READY"):
        with repo.connect() as conn:
            conn.execute("UPDATE rag.active_corpus SET corpus_version=%s", (version,))
    assert repo.snapshot()["corpus_version"] != version


def test_partial_staging_readback_rolls_back(repo, compiled, monkeypatch):
    original_read = repo._read

    def remove_chunk_then_read(conn, version):
        conn.execute(
            "DELETE FROM rag.chunks WHERE corpus_version=%s AND chunk_id="
            "(SELECT min(chunk_id) FROM rag.chunks WHERE corpus_version=%s)",
            (version, version),
        )
        return original_read(conn, version)

    monkeypatch.setattr(repo, "_read", remove_chunk_then_read)
    with pytest.raises(CorpusError, match="INCOMPLETE_CHUNK_SNAPSHOT"):
        repo.ingest(compiled)
    with repo.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM rag.corpora").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM rag.active_corpus").fetchone()["n"] == 0
