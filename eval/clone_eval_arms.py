"""Clone fresh paired arms from an already prepared, clean M1 seed database."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from psycopg.conninfo import make_conninfo

from src.rag.config import ROOT


def clone_arms(run_id: str, seed_run_id: str) -> dict:
    for value in (run_id, seed_run_id):
        if not re.fullmatch(r"[a-z0-9_]{1,24}", value):
            raise ValueError("Run IDs must be <=24 lowercase letters, digits, or underscores")
    values = dotenv_values(ROOT / ".env")
    base = values.get("DATABASE_URL")
    if not base:
        raise RuntimeError("DATABASE_URL is required as the PostgreSQL endpoint")
    seed_name = f"btc_m1_seed_{seed_run_id}"
    names = {"seed": seed_name, "full": f"btc_m1_full_{run_id}",
             "base": f"btc_m1_base_{run_id}"}
    base_conn = make_conninfo(base, dbname="postgres")
    with psycopg.connect(base_conn, autocommit=True) as admin:
        existing = {row[0] for row in admin.execute(
            "SELECT datname FROM pg_database WHERE datname=ANY(%s)",
            ([names["full"], names["base"]],))}
        if existing:
            raise ValueError(f"Refusing to replace run databases: {sorted(existing)}")
        seed_dsn = make_conninfo(base, dbname=seed_name)
        with psycopg.connect(seed_dsn, options="-c default_transaction_read_only=on "
                             "-c statement_timeout=10000") as seed:
            if seed.execute("SELECT current_database()").fetchone()[0] != seed_name:
                raise ValueError("Seed database name mismatch")
            state = {table: seed.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("live_calls", "live_turns", "live_customer_facts",
                                   "live_orders", "memory.sessions", "memory.facts",
                                   "memory.working_states", "memory.episodes")}
            if any(state.values()):
                raise ValueError("Seed is not clean; refusing to clone runtime state")
            rag = seed.execute("SELECT count(*) FROM rag.embeddings").fetchone()[0]
            dense = seed.execute("SELECT count(*) FROM rag.dense_corpora").fetchone()[0]
            if rag != 97 or dense != 1:
                raise ValueError("Seed does not contain the verified dense RAG snapshot")
        for role in ("full", "base"):
            admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(names[role]), sql.Identifier(seed_name)))
    out = ROOT / "reports/eval" / run_id
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"run_id": run_id, "databases": names,
                "source": f"clean seed {seed_name}; cloned before live turns"}
    (out / "dbs.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ready", "seed": seed_name,
                      "arms": {"full": names["full"], "baseline": names["base"]},
                      "initial_state": state, "rag_embeddings": rag}, ensure_ascii=True))
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--seed-run-id", required=True)
    args = parser.parse_args()
    clone_arms(args.run_id, args.seed_run_id)


if __name__ == "__main__":
    main()
