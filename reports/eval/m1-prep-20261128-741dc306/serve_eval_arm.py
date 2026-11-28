"""Launch one isolated local FastAPI arm for this smoke run."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("baseline", "full"))
    args = parser.parse_args()
    meta = json.loads((Path(__file__).parent / "dbs.json").read_text(encoding="utf-8"))
    values = dotenv_values(ROOT / ".env")
    os.environ["DATABASE_URL"] = make_conninfo(
        values["DATABASE_URL"], dbname=meta["databases"][args.role]
    )
    os.environ["LLM_PROVIDER"] = "openai"
    os.environ["OPENAI_MODEL"] = "gpt-5-nano"
    import uvicorn

    uvicorn.run(
        "src.agent.api:app", host="127.0.0.1",
        port=8001 if args.role == "baseline" else 8002,
        access_log=False, log_level="warning",
    )


if __name__ == "__main__":
    main()
