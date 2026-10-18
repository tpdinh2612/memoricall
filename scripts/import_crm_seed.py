"""Local MEM-001 entrypoint; stdout never contains raw customer data/credentials."""

import argparse
import json
import os
from pathlib import Path

import psycopg
from pydantic import ValidationError

from src.memory.database import SeedStore, migrate
from src.memory.models import Namespace
from src.memory.seed_adapter import load_seed

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DSN = "postgresql://telesale:local_mem001_only@127.0.0.1:55432/telesale_memory"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=Path, default=ROOT / "data/btc/catalog/crm_seed.json")
    parser.add_argument("--run-id", default="mem001-local")
    parser.add_argument("--scenario-id", default="crm-seed")
    parser.add_argument("--config", choices=["full", "baseline_no_memory"], default="full")
    args = parser.parse_args()
    try:
        bundle = load_seed(args.seed)
        ns = Namespace(run_id=args.run_id, config=args.config, scenario_id=args.scenario_id)
        dsn = os.environ.get("DATABASE_URL", DEFAULT_DSN)
        migrate(dsn)
        report = SeedStore(dsn).import_seed(ns, bundle)
        print(json.dumps(report))
    except (ValidationError, ValueError, OSError, psycopg.Error) as exc:
        # Pydantic.errors() and DB exception details can contain PII or passwords.
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
