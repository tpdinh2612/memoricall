"""Serve one arm of an isolated text evaluation prepared by prepare_text_eval."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import psycopg

from src.agent.runtime_profile import PROFILES, configure_process, resolve_profile


ROOT = Path(__file__).resolve().parents[1]


def _load_runtime_environment(values: dict[str, str | None], provider: str) -> None:
    for key, value in values.items():
        if value is not None and key not in ("DATABASE_URL", "RAG_DATABASE_URL"):
            os.environ.setdefault(key, value)
    os.environ["LLM_PROVIDER"] = provider
    if provider == "openai":
        api_key = values.get("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required in .env")
        # Prefer the explicitly refreshed local .env key over a stale inherited value.
        os.environ["OPENAI_API_KEY"] = api_key
        os.environ["OPENAI_MODEL"] = "gpt-5-nano"
    elif provider == "local_vllm":
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ["LOCAL_LLM_MODEL"] = "Qwen/Qwen3-8B"
        os.environ.setdefault("LOCAL_LLM_BASE_URL", "http://127.0.0.1:8000/v1")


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
    parser.add_argument("--provider", choices=("openai", "gemini", "local_vllm"), default="openai",
                        help="Provider for this isolated evaluation arm")
    args = parser.parse_args()
    values = dotenv_values(ROOT / ".env")
    _load_runtime_environment(values, args.provider)
    profile_name = "full" if args.role == "full" else "baseline"
    profile = PROFILES[profile_name]
    if args.dsn_source == "env":
        profile, dsn = resolve_profile(profile_name)
    else:
        dsn = _database_url(args.role, args.dsn_source, values, args.run_id)
        expected_prefix = "btc_m1_full_" if args.role == "full" else "btc_m1_base"
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            actual = conn.execute("SELECT current_database()").fetchone()[0]
        if actual != conninfo_to_dict(dsn).get("dbname"):
            raise ValueError("Manifest database identity could not be verified")
        if not actual.startswith(expected_prefix):
            raise ValueError("Manifest database is not an owned evaluation database")
    configure_process(profile, dsn)
    import uvicorn

    uvicorn.run("src.agent.api:app", host="127.0.0.1",
                port=profile.port,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
