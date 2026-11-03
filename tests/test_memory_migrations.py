"""Clean install and 0001 upgrade in disposable databases, never reset user data."""

import hashlib
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from src.memory import database
from src.memory.database import SeedStore, migrate

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("upgrade", [False, True], ids=["clean-install", "upgrade-0001"])
def test_clean_and_upgrade_database(dsn, namespace, bundle, monkeypatch, upgrade, tmp_path):
    name = "test_mem002_" + uuid4().hex
    local = make_conninfo(dsn, dbname=name)
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        old_digest = None
        if upgrade:
            migration = (ROOT / "migrations/0001_memory_identity.sql").read_text("utf-8").encode()
            old_digest = hashlib.sha256(migration).hexdigest()
            with psycopg.connect(local) as conn:
                conn.execute(migration)
                conn.execute(
                    "CREATE TABLE memory.schema_migrations"
                    "(version text PRIMARY KEY,sha256 text NOT NULL)"
                )
                conn.execute(
                    "INSERT INTO memory.schema_migrations VALUES ('0001',%s)", (old_digest,)
                )
            with monkeypatch.context() as scoped:
                scoped.setattr(database, "backfill_seed_episodes", lambda *_: None)
                SeedStore(local).import_seed(namespace, bundle)
        migrate(local)
        migrate(local)
        store = SeedStore(local)
        store.import_seed(namespace, bundle)
        assert store.counts(namespace) == bundle.counts()
        with psycopg.connect(local) as conn:
            rows = conn.execute(
                "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
            ).fetchall()
            expected = {
                p.name.split("_", 1)[0]: hashlib.sha256(p.read_text("utf-8").encode()).hexdigest()
                for p in sorted((ROOT / "migrations").glob("[0-9][0-9][0-9][0-9]_*.sql"))
            }
            assert dict(rows) == expected
            if old_digest:
                assert rows[0][1] == old_digest
            assert conn.execute("SELECT count(*) FROM memory.episodes").fetchone()[0] == 3
            assert (
                str(conn.execute("SELECT namespace_id FROM memory.namespaces").fetchone()[0])
                == namespace.namespace_id
            )
        altered = tmp_path / "migrations"
        altered.mkdir()
        (altered / "0001_memory_identity.sql").write_text(
            "-- altered historical migration", "utf-8"
        )
        monkeypatch.setattr(database, "ROOT", tmp_path)
        with pytest.raises(ValueError, match="checksum changed"):
            migrate(local)
    finally:
        # Only the database created in this test can reach this cleanup statement.
        assert name.startswith("test_mem002_") and len(name) == len("test_mem002_") + 32
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
