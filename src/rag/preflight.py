"""Read-only diagnostics. No migration runner, evaluator or QA imports."""

from __future__ import annotations

import importlib.metadata
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from src.rag.config import ROOT, RagConfig

DEPENDENCIES = (
    "pydantic",
    "psycopg",
    "psycopg-binary",
    "torch",
    "transformers",
    "safetensors",
    "pgvector",
    "rank-bm25",
    "psutil",
)
MODEL_FILES = ("config.json", "tokenizer.json", "tokenizer_config.json", "model.safetensors")
RAG_LOCK = ROOT / "requirements" / "rag-win-py312.lock"
PINNED_REQUIREMENT = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)==([^\s;\\]+)")


def rag_locked_versions() -> dict[str, str]:
    """Read exact RAG pins from its dedicated, hash-locked requirements file."""
    locked = {}
    for line in RAG_LOCK.read_text(encoding="utf-8").splitlines():
        match = PINNED_REQUIREMENT.match(line)
        if match:
            name = match.group(1).lower().replace("_", "-")
            if name in locked:
                raise ValueError(f"Duplicate RAG lock requirement: {name}")
            locked[name] = match.group(2)
    missing = set(DEPENDENCIES) - locked.keys()
    if missing:
        raise ValueError(f"RAG lock missing dependencies: {sorted(missing)}")
    return locked


def dependency_check() -> dict:
    versions = {}
    locked = rag_locked_versions()
    for name in DEPENDENCIES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    mismatches = {
        name: {"installed": version, "locked": locked.get(name)}
        for name, version in versions.items()
        if version is not None and version != locked.get(name)
    }
    status = "missing" if not all(versions.values()) else "mismatch" if mismatches else "ok"
    return {"status": status, "versions": versions, "lock_mismatches": mismatches}


def cache_root(config: RagConfig) -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    return ROOT / config.embedding.cache_dir


def model_cache_check(config: RagConfig) -> dict:
    path = (
        cache_root(config)
        / "models--intfloat--multilingual-e5-small"
        / "snapshots"
        / config.embedding.revision
    )
    missing = [name for name in MODEL_FILES if not (path / name).is_file()]
    return {
        "status": "missing" if missing else "cached_not_loaded",
        "snapshot": str(path),
        "missing_files": missing,
        "bytes": sum(p.stat().st_size for p in path.glob("*") if p.is_file()),
    }


def database_check(config: RagConfig, *, connect=None, environ=None) -> dict:
    env = os.environ if environ is None else environ
    db = config.database
    dsn = env.get(db.dsn_env) or env.get(db.fallback_env)
    if not dsn:
        return {"status": "unconfigured", "hint": "Set RAG_DATABASE_URL or DATABASE_URL"}
    try:
        if connect is None:
            import psycopg

            connect = psycopg.connect
        with connect(
            dsn,
            connect_timeout=db.connect_timeout_seconds,
            options=(
                "-c default_transaction_read_only=on "
                f"-c statement_timeout={db.statement_timeout_ms}"
            ),
        ) as conn:
            row = conn.execute(
                "SELECT current_setting('transaction_read_only'), current_setting('server_version')"
            ).fetchone()
            if not row or row[0] != "on":
                return {"status": "error", "code": "READ_ONLY_NOT_ENFORCED"}
            extensions = conn.execute(
                "SELECT extname, extversion FROM pg_extension WHERE extname='vector'"
            ).fetchall()
            tables = conn.execute(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_schema IN ('memory','rag') ORDER BY 1,2"
            ).fetchall()
            distance = None
            if extensions:
                probe = conn.execute("SELECT '[1,0,0]'::vector <=> '[0,1,0]'::vector").fetchone()
                distance = probe[0] if probe else None
            return {
                "status": "ok" if extensions and distance == 1.0 else "missing_vector",
                "read_only": True,
                "server_version": row[1],
                "extensions": extensions,
                "tables": tables,
                "cosine_probe": distance,
            }
    except Exception as exc:
        # Never echo a DSN or provider exception containing credentials.
        return {
            "status": "error",
            "error_type": type(exc).__name__,
            "sqlstate": getattr(exc, "sqlstate", None),
        }


def hardware_check() -> dict:
    result = {
        "python": platform.python_version(),
        "executable": sys.executable,
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
    }
    try:
        import psutil

        mem = psutil.virtual_memory()
        result.update(
            ram_total_bytes=mem.total,
            ram_available_bytes=mem.available,
            disk_free_bytes=shutil.disk_usage(ROOT).free,
        )
    except ImportError:
        result["resources_status"] = "psutil_missing"
    return result


def docker_check() -> dict:
    try:
        proc = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}} {{.Image}} {{.Status}}"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        return {
            "status": "ok" if proc.returncode == 0 else "unavailable",
            "containers": proc.stdout.strip().splitlines() if proc.returncode == 0 else [],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "unavailable", "error_type": type(exc).__name__}
