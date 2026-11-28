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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--role", choices=("full", "baseline"), required=True)
    args = parser.parse_args()
    manifest = json.loads((ROOT / "reports/eval" / args.run_id / "dbs.json").read_text(
        encoding="utf-8"))
    values = dotenv_values(ROOT / ".env")
    for key, value in values.items():
        if value is not None and key not in ("DATABASE_URL", "RAG_DATABASE_URL"):
            os.environ.setdefault(key, value)
    os.environ["DATABASE_URL"] = make_conninfo(
        values["DATABASE_URL"], dbname=manifest["databases"][
            "full" if args.role == "full" else "base"])
    os.environ["LLM_PROVIDER"] = "openai"
    os.environ["OPENAI_MODEL"] = "gpt-5-nano"
    uvicorn.run("src.agent.api:app", host="127.0.0.1",
                port=8002 if args.role == "full" else 8001,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
