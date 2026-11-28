"""Clone a verified prior eval snapshot for a small provisional paired replay.

The template and its database are read only. New clones may contain prior
unrelated smoke calls; selected scenario phones are checked for overlap.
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--template-db", required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9_]{1,24}", args.run_id):
        raise ValueError("Invalid run ID")
    if not re.fullmatch(r"[a-zA-Z0-9_]{1,63}", args.template_db):
        raise ValueError("Invalid template database name")
    scenarios = [json.loads(p.read_text(encoding="utf-8")) for p in args.dataset.glob(
        "M1-*.json")]
    phones = [s["customer_phone"] for s in scenarios]
    if not scenarios or len(phones) != len(set(phones)):
        raise ValueError("Expected distinct scenario phones")
    base = dotenv_values(ROOT / ".env")["DATABASE_URL"]
    with psycopg.connect(make_conninfo(base, dbname=args.template_db)) as conn:
        existing_phones = conn.execute(
            "SELECT phone FROM live_customers WHERE phone = ANY(%s)", (phones,)).fetchall()
        if existing_phones:
            raise ValueError("Selected scenarios overlap the source database")
        if conn.execute("SELECT count(*) FROM live_products").fetchone()[0] != 136:
            raise ValueError("Source catalog is not the verified 136-SKU snapshot")
        if not conn.execute("SELECT 1 FROM rag.dense_corpora LIMIT 1").fetchone():
            raise ValueError("Source does not contain dense RAG")
        prior_calls = conn.execute("SELECT count(*) FROM live_calls").fetchone()[0]
        prior_turns = conn.execute("SELECT count(*) FROM live_turns").fetchone()[0]
    names = {"full": f"btc_m1_qfull_{args.run_id}",
             "base": f"btc_m1_qbase_{args.run_id}"}
    with psycopg.connect(make_conninfo(base, dbname="postgres"), autocommit=True) as conn:
        existing = {row[0] for row in conn.execute(
            "SELECT datname FROM pg_database WHERE datname = ANY(%s)",
            (list(names.values()),))}
        if existing:
            raise ValueError(f"Refusing to reuse databases: {sorted(existing)}")
        for role in ("full", "base"):
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(names[role]), sql.Identifier(args.template_db)))
    values = dotenv_values(ROOT / ".env")
    for role in ("full", "base"):
        env = os.environ.copy()
        env.update({k: v for k, v in values.items() if v is not None
                    and k not in ("DATABASE_URL", "RAG_DATABASE_URL")})
        env["DATABASE_URL"] = make_conninfo(base, dbname=names[role])
        result = subprocess.run(
            [sys.executable, "-m", "eval.seed_identity", "--dataset", str(args.dataset),
             "--smoke", "--apply"], cwd=ROOT, env=env)
        if result.returncode:
            raise SystemExit(result.returncode)
    path = ROOT / "reports/eval" / args.run_id / "dbs.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": args.run_id, "databases": names,
                                "template_database": args.template_db,
                                "preexisting_unrelated_calls_per_arm": prior_calls,
                                "preexisting_unrelated_turns_per_arm": prior_turns,
                                "selected_phone_overlap": 0}, indent=2) + "\n",
                    encoding="utf-8")
    print(json.dumps({"status": "ready", "dbs_manifest": str(path.relative_to(ROOT)),
                      "prior_unrelated_calls": prior_calls,
                      "prior_unrelated_turns": prior_turns}))


if __name__ == "__main__":
    main()
