"""R0 diagnostics only; check never downloads models or writes database objects."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rag.config import load_config  # noqa: E402
from src.rag.preflight import (  # noqa: E402
    database_check,
    dependency_check,
    docker_check,
    hardware_check,
    model_cache_check,
)


def smoke_process(path: Path, timeout: int) -> dict:
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--config", str(path), "model-smoke"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
        return json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
        return {"status": "error", "error_type": type(exc).__name__}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/rag.toml")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="read-only DB/dependency/cache diagnostics")
    check.add_argument("--model-smoke", action="store_true", help="load cached real model in child")
    smoke = commands.add_parser("model-smoke", help="synthetic local embedding feasibility probe")
    smoke.add_argument(
        "--download", action="store_true", help="explicitly allow model cache download"
    )
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except Exception as exc:
        print(json.dumps({"status": "config_error", "error_type": type(exc).__name__}))
        return 2
    if args.command == "model-smoke":
        try:
            from src.rag.model_smoke import run_smoke

            report = run_smoke(config, download=args.download)
        except Exception as exc:
            report = {
                "status": "error",
                "error_type": type(exc).__name__,
                "hint": "Install RAG lock; explicitly download pinned model before offline check",
            }
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if report["status"] == "ok" else 1
    report = {
        "stage": "R0",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "config_hash": config.config_hash,
        "space_id": config.embedding.space_id,
        "dependencies": dependency_check(),
        "hardware": hardware_check(),
        "docker": docker_check(),
        "database": database_check(config),
        "model_cache": model_cache_check(config),
        "model": smoke_process(args.config, config.embedding.smoke_timeout_seconds)
        if args.model_smoke
        else {"status": "not_run", "hint": "Use check --model-smoke"},
        "answer_provider": {
            "status": "unconfigured",
            "owner": "Phung + Minh Anh",
            "blocks": "integrated_ready_R7",
        },
    }
    report["r0_live_ready"] = all(
        report[key]["status"] == "ok" for key in ("dependencies", "database", "model")
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["r0_live_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
