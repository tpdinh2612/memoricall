"""Serve one arm of an isolated text evaluation prepared by prepare_text_eval."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import uvicorn
from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo


ROOT = Path(__file__).resolve().parents[1]


def _database_url(role: str, dsn_source: str, values: dict[str, str | None],
                  run_id: str) -> str:
    if dsn_source == "env":
        key = "FULL_DSN" if role == "full" else "BASELINE_DSN"
        dsn = os.getenv(key) or values.get(key)
        if not dsn:
            raise ValueError(f"{key} is required for --dsn-source env")
        return dsn
    manifest = json.loads((ROOT / "reports/eval" / run_id / "dbs.json").read_text(
        encoding="utf-8"))
    db_key = "full" if role == "full" else "base"
    if not values.get("DATABASE_URL"):
        raise ValueError("DATABASE_URL is required as the endpoint for manifest DSNs")
    return make_conninfo(values["DATABASE_URL"], dbname=manifest["databases"][db_key])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--role", choices=("full", "baseline"), required=True)
    parser.add_argument("--dsn-source", choices=("env", "manifest"), default="env",
                        help="Use role-specific DSNs or the prepared run manifest")
    args = parser.parse_args()
    values = dotenv_values(ROOT / ".env")
    for key, value in values.items():
        if value is not None and key not in ("DATABASE_URL", "RAG_DATABASE_URL"):
            os.environ.setdefault(key, value)
    os.environ["DATABASE_URL"] = _database_url(
        args.role, args.dsn_source, values, args.run_id)
    os.environ["M1_EVAL_MODE"] = "1"
    os.environ["LLM_PROVIDER"] = "openai"
    os.environ["OPENAI_MODEL"] = "gpt-5-nano"
    uvicorn.run("src.agent.api:app", host="127.0.0.1",
                port=8002 if args.role == "full" else 8001,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
