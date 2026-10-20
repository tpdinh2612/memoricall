"""Checksummed ordered migrations and immutable BTC seed/identity persistence."""

from __future__ import annotations

import hashlib
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from src.memory.identity import resolve_identity
from src.memory.models import VERSION, Fact, IdentityRequest, IdentityResult, Namespace, Session
from src.memory.seed_adapter import SeedBundle

ROOT = Path(__file__).resolve().parents[2]


def migrate(dsn: str) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(16001001)")
        conn.execute("CREATE SCHEMA IF NOT EXISTS memory")
        conn.execute("""CREATE TABLE IF NOT EXISTS memory.schema_migrations
                     (version text PRIMARY KEY, sha256 text NOT NULL)""")
        for path in sorted((ROOT / "migrations").glob("[0-9][0-9][0-9][0-9]_*.sql")):
            version = path.name.split("_", 1)[0]
            migration = path.read_text(encoding="utf-8").encode("utf-8")
            digest = hashlib.sha256(migration).hexdigest()
            old = conn.execute(
                "SELECT sha256 FROM memory.schema_migrations WHERE version=%s", (version,)
            ).fetchone()
            if old:
                if old[0] != digest:
                    raise ValueError("applied migration checksum changed; add a new migration")
                continue
            conn.execute(migration)
            conn.execute("INSERT INTO memory.schema_migrations VALUES (%s,%s)", (version, digest))


def backfill_seed_episodes(conn: psycopg.Connection, nid: str) -> None:
    conn.execute(
        """INSERT INTO memory.episodes
        SELECT namespace_id,session_id,jsonb_build_object(
          'schema_version','1.0','record_type','episode','session_id',session_id,
          'customer_id',customer_id,'need_id',need_id,'call_date',call_date::text,
          'revision',1,'summary',COALESCE(summary,''),'outcome',outcome,
          'fact_ids','[]'::jsonb,'advice','[]'::jsonb,'open_items','[]'::jsonb,'source',source)
        FROM memory.sessions s WHERE namespace_id=%s AND source->>'kind'='seed'
        AND NOT EXISTS (SELECT 1 FROM memory.memory_deletions d
            WHERE d.namespace_id=s.namespace_id AND d.customer_id=s.customer_id)
        ON CONFLICT DO NOTHING""",
        (nid,),
    )


class SeedStore:
    def __init__(self, dsn: str):
        self.dsn = dsn

    def import_seed(self, namespace: Namespace, bundle: SeedBundle) -> dict:
        # Revalidate even when a caller has used model_construct/model_copy.
        bundle = SeedBundle.model_validate_json(bundle.model_dump_json())
        nid = namespace.namespace_id
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO memory.namespaces VALUES (%s,%s,%s,%s)
                         ON CONFLICT DO NOTHING""",
                (nid, namespace.run_id, namespace.config, namespace.scenario_id),
            )
            conn.execute(
                "SELECT namespace_id FROM memory.namespaces WHERE namespace_id=%s FOR UPDATE",
                (nid,),
            )
            old = conn.execute(
                "SELECT sha256, counts FROM memory.seed_imports WHERE namespace_id=%s", (nid,)
            ).fetchone()
            if old:
                if old[0] != bundle.sha256:
                    raise ValueError(
                        "seed changed; use a new namespace, do not overwrite runtime memory"
                    )
                backfill_seed_episodes(conn, nid)
                return {"status": "duplicate", "counts": old[1]}
            for c in bundle.customers:
                conn.execute(
                    """INSERT INTO memory.customers VALUES (%s,%s,%s,%s,%s,%s)""",
                    (
                        nid,
                        c.customer_id,
                        c.name,
                        c.honorific,
                        c.region,
                        Jsonb(c.source.model_dump(mode="json")),
                    ),
                )
            for i in bundle.identities:
                conn.execute(
                    """INSERT INTO memory.customer_identities VALUES
                             (%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        nid,
                        i.identity_id,
                        i.customer_id,
                        i.kind,
                        i.value,
                        i.verification,
                        Jsonb(i.source.model_dump(mode="json")),
                    ),
                )
            for s in bundle.sessions:
                conn.execute(
                    """INSERT INTO memory.sessions VALUES
                             (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        nid,
                        s.session_id,
                        s.customer_id,
                        s.need_id,
                        s.channel,
                        s.call_date,
                        s.started_at,
                        s.ended_at,
                        s.status,
                        s.summary,
                        s.outcome,
                        Jsonb(s.source.model_dump(mode="json")),
                    ),
                )
            conn.execute(
                "INSERT INTO memory.seed_imports(namespace_id,sha256,schema_version,counts)"
                " VALUES (%s,%s,%s,%s)",
                (nid, bundle.sha256, VERSION, Jsonb(bundle.counts())),
            )
            backfill_seed_episodes(conn, nid)
        return {"status": "imported", "counts": bundle.counts()}

    def resolve(self, request: IdentityRequest) -> IdentityResult:
        with psycopg.connect(self.dsn) as conn:

            def lookup(ns: Namespace, kind: str, value: str) -> set[str]:
                rows = conn.execute(
                    """SELECT customer_id FROM memory.customer_identities
                    WHERE namespace_id=%s AND kind=%s AND value=%s""",
                    (ns.namespace_id, kind, value),
                ).fetchall()
                return {r[0] for r in rows}

            return resolve_identity(request, lookup)

    def seed_history(self, request: IdentityRequest) -> list[Session]:
        # Never trust a customer_id claimed by the caller. Resolve first.
        result = self.resolve(request)
        if request.namespace.config == "baseline_no_memory" or result.status != "resolved":
            return []
        with psycopg.connect(self.dsn) as conn:
            rows = conn.execute(
                """SELECT session_id,customer_id,need_id,channel,call_date,
                started_at,ended_at,status,summary,outcome,source FROM memory.sessions
                WHERE namespace_id=%s AND customer_id=%s ORDER BY call_date,session_id""",
                (request.namespace.namespace_id, result.customer_id),
            ).fetchall()
        keys = [
            "session_id",
            "customer_id",
            "need_id",
            "channel",
            "call_date",
            "started_at",
            "ended_at",
            "status",
            "summary",
            "outcome",
            "source",
        ]
        return [Session.model_validate(dict(zip(keys, row, strict=True))) for row in rows]

    def insert_fact(self, namespace: Namespace, fact: Fact) -> None:
        """Validated insert to exercise model/DB constraints, not a write policy engine."""
        fact = Fact.model_validate_json(fact.model_dump_json())
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                """INSERT INTO memory.facts VALUES
                (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    namespace.namespace_id,
                    fact.fact_id,
                    fact.customer_id,
                    fact.scope_id,
                    fact.subject,
                    fact.key,
                    Jsonb(fact.value),
                    fact.status,
                    fact.observed_at,
                    fact.valid_from,
                    fact.valid_to,
                    fact.supersedes,
                    Jsonb(fact.source.model_dump(mode="json")),
                ),
            )

    def counts(self, namespace: Namespace) -> dict[str, int]:
        with psycopg.connect(self.dsn) as conn:
            # Table names are constants, never user input.
            result: dict[str, int] = {}
            for key, table in [
                ("customers", "customers"),
                ("identities", "customer_identities"),
                ("sessions", "sessions"),
                ("facts", "facts"),
            ]:
                query = sql.SQL("SELECT count(*) FROM {} WHERE namespace_id=%s").format(
                    sql.Identifier("memory", table)
                )
                row = conn.execute(query, (namespace.namespace_id,)).fetchone()
                if row is None:
                    raise RuntimeError("aggregate count returned no row")
                result[key] = row[0]
            return result
