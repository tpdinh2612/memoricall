"""Create two owned, isolated PostgreSQL databases for a paired text replay.

The source database in .env is used only as a connection endpoint. No existing
database is modified or removed. Run IDs must be unique; existing names fail.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from psycopg.conninfo import make_conninfo


ROOT = Path(__file__).resolve().parents[1]


def _scenario_count(dataset: Path) -> int:
    return sum(1 for path in dataset.glob("*.json") if not path.name.startswith("_"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--resume-seed", action="store_true",
                        help="Resume only an owned seed whose catalog/identity prep completed")
    parser.add_argument("--rag-source-role", choices=("baseline", "full"), default="baseline",
                        help="Verified read-only RAG snapshot source")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9_]{1,24}", args.run_id):
        raise ValueError("Run ID must be <=24 lowercase letters, digits or underscores")
    base = dotenv_values(ROOT / ".env")["DATABASE_URL"]
    names = {role: f"btc_m1_{role}_{args.run_id}" for role in ("seed", "full", "base")}
    with psycopg.connect(make_conninfo(base, dbname="postgres"), autocommit=True) as conn:
        existing = {row[0] for row in conn.execute(
            "SELECT datname FROM pg_database WHERE datname = ANY(%s)",
            (list(names.values()),))}
        if args.resume_seed:
            if existing != {names["seed"]}:
                raise ValueError(f"Resume needs only the owned seed database: {sorted(existing)}")
        else:
            if existing:
                raise ValueError(f"Refusing to reuse databases: {sorted(existing)}")
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                sql.Identifier(names["seed"])))

    env = os.environ.copy()
    env.update({k: v for k, v in dotenv_values(ROOT / ".env").items()
                if v is not None and k not in ("DATABASE_URL", "RAG_DATABASE_URL")})
    env["DATABASE_URL"] = make_conninfo(base, dbname=names["seed"])
    commands = (
        ["scripts/rag_cli.py", "migrate"],
        ["-m", "scripts.ingest_eval_catalog", "--apply"],
        ["-m", "eval.seed_identity", "--dataset", str(args.dataset), "--smoke", "--apply"],
        ["-m", "eval.copy_rag_snapshot", "--run-id", args.run_id,
         "--source-role", args.rag_source_role],
    )
    if args.resume_seed:
        with psycopg.connect(env["DATABASE_URL"]) as conn:
            catalog_count = conn.execute("SELECT count(*) FROM live_products").fetchone()[0]
            identity_count = conn.execute("SELECT count(*) FROM live_customers").fetchone()[0]
            scenario_count = _scenario_count(args.dataset)
            if catalog_count != 136 or identity_count != scenario_count:
                raise ValueError("Seed content does not match expected catalog/identities")
        commands = commands[-1:]
    for command in commands:
        print(json.dumps({"step": command[0:3]}, ensure_ascii=True), flush=True)
        result = subprocess.run([sys.executable, *command], cwd=ROOT, env=env)
        if result.returncode:
            raise SystemExit(result.returncode)

    with psycopg.connect(make_conninfo(base, dbname="postgres"), autocommit=True) as conn:
        for role in ("full", "base"):
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(names[role]), sql.Identifier(names["seed"])))
    path = ROOT / "reports/eval" / args.run_id / "dbs.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": args.run_id, "databases": names,
                                "source": "new isolated seed, cloned before any live turns"},
                               indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ready", "dbs_manifest": str(path.relative_to(ROOT))}))


if __name__ == "__main__":
    main()
