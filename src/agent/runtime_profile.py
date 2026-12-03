"""Resolve and validate process-local database settings before app imports."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict


ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Profile:
    name: str
    dsn_key: str
    database: str
    port: int
    eval_mode: bool
    memory_config: str | None


PROFILES = {
    "baseline": Profile("baseline", "BASELINE_DSN", "telesale_eval_baseline", 8002, True,
                        "baseline_no_memory"),
    "full": Profile("full", "FULL_DSN", "telesale_eval_full", 8003, True, "full"),
    "live": Profile("live", "LIVE_DSN", "telesale_memory", 8004, False, "full"),
}


def _target(dsn: str, key: str) -> tuple[str, int, str]:
    try:
        values = conninfo_to_dict(dsn)
    except Exception as exc:
        raise ValueError(f"{key} is malformed ({type(exc).__name__})") from None
    database = values.get("dbname")
    if not database:
        raise ValueError(f"{key} must name a database")
    host = values.get("host", "localhost").lower()
    port = int(values.get("port", "5432"))
    return host, port, database


def validate_profile_targets(values: dict[str, str | None]) -> dict[str, str]:
    """Check required names and reject database aliasing before any app import."""
    dsns: dict[str, str] = {}
    targets: dict[tuple[str, int, str], str] = {}
    for key, database in (("DATABASE_URL", "btc_m1_dev_741dc306"),
                          ("BASELINE_DSN", "telesale_eval_baseline"),
                          ("FULL_DSN", "telesale_eval_full"),
                          ("LIVE_DSN", "telesale_memory")):
        dsn = values.get(key)
        if not dsn:
            raise ValueError(f"{key} is required")
        target = _target(dsn, key)
        if target[2] != database:
            raise ValueError(f"{key} must target its assigned application database")
        if target in targets:
            raise ValueError(f"{key} and {targets[target]} target the same database")
        targets[target] = key
        dsns[key] = dsn
    return dsns


def resolve_profile(name: str, *, env: dict[str, str] | None = None,
                    dotenv_path: Path | None = None) -> tuple[Profile, str]:
    if name == "dev":
        raise ValueError("DEV database is preserved and offline; the application profile is disabled")
    if name not in PROFILES:
        raise ValueError("profile must be baseline, full, or live")
    profile = PROFILES[name]
    values = dotenv_values(dotenv_path or ROOT / ".env")
    source = os.environ if env is None else env
    effective = {key: source.get(key) or values.get(key) for key in
                 ("DATABASE_URL", "BASELINE_DSN", "FULL_DSN", "LIVE_DSN")}
    dsns = validate_profile_targets(effective)
    selected = dsns[profile.dsn_key]
    with psycopg.connect(selected, connect_timeout=5) as conn:
        actual = conn.execute("SELECT current_database()").fetchone()[0]
    if actual != profile.database:
        raise ValueError(f"{profile.dsn_key} connected to an unexpected database")
    return profile, selected


def configure_process(profile: Profile, dsn: str) -> None:
    """Set selected DB identity for FastAPI, MCP and RAG in this process only."""
    values = dotenv_values(ROOT / ".env")
    for key, value in values.items():
        if value is not None and key not in {
            "DATABASE_URL", "RAG_DATABASE_URL", "BASELINE_DSN", "FULL_DSN", "LIVE_DSN"
        }:
            os.environ.setdefault(key, value)
    os.environ["DATABASE_URL"] = dsn
    os.environ["RAG_DATABASE_URL"] = dsn
    os.environ["M1_EVAL_MODE"] = "1" if profile.eval_mode else "0"
    os.environ["APP_PROFILE"] = profile.name
    os.environ["AGENT_ENVIRONMENT"] = "LIVE" if profile.name == "live" else profile.name.upper()
    if profile.memory_config:
        os.environ["APP_MEMORY_CONFIG"] = profile.memory_config
    else:
        os.environ.pop("APP_MEMORY_CONFIG", None)
