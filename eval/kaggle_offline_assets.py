"""Small integrity and environment helpers shared by offline M1 notebooks."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


def verify_sha256_manifest(root: Path, manifest: Path) -> dict[str, str]:
    verified: dict[str, str] = {}
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        digest, relative = line.split(None, 1)
        relative = relative.lstrip("*")
        path = (root / relative).resolve()
        if root.resolve() not in path.parents:
            raise ValueError("Checksum path escapes asset root")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError(f"Checksum mismatch: {relative}")
        verified[relative] = actual
    if not verified:
        raise ValueError("Checksum manifest is empty")
    return verified


def force_local_inference(model_path: Path, *, base_url: str = "http://127.0.0.1:8000/v1") -> None:
    if not model_path.is_dir() or not (model_path / "config.json").is_file():
        raise FileNotFoundError("Pinned local runtime model is incomplete")
    if base_url not in {"http://127.0.0.1:8000/v1", "http://localhost:8000/v1"}:
        raise ValueError("The offline runtime endpoint must be local")
    os.environ.update({
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "HF_DATASETS_OFFLINE": "1", "DO_NOT_TRACK": "1",
        "LLM_PROVIDER": "local_vllm", "LOCAL_LLM_MODEL": str(model_path),
        "LOCAL_LLM_BASE_URL": base_url,
    })
    for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        os.environ.pop(key, None)


def frozen_dataset_counts(dataset: Path) -> dict[str, int]:
    scenarios = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(dataset.glob("*.json"))
                 if not path.name.startswith("_")]
    hard = sum(bool(row.get("hard_case")) for row in scenarios)
    calls = [call for row in scenarios for call in row.get("calls", {}).values()]
    turns = sum(len(call.get("customer_turns_asr") or call.get("customer_turns", []))
                for call in calls)
    counts = {"scenarios": len(scenarios), "normal": len(scenarios) - hard,
              "hard": hard, "calls": len(calls), "customer_turns": turns}
    if counts != {"scenarios": 27, "normal": 20, "hard": 7,
                  "calls": 66, "customer_turns": 186}:
        raise ValueError("Frozen M1 coverage differs from the locked benchmark")
    return counts
