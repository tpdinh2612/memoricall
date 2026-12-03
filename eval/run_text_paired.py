"""Fast paired text replay for provisional, automatically labeled M1 candidates.

Runs scenarios in parallel across separate customers and databases. Gold labels
are never sent to FastAPI. The output is raw evidence, not official M1 scoring.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from dotenv import dotenv_values

from eval.run_eval import _append, _call, _environment, _trace, _write


ROOT = Path(__file__).resolve().parents[1]


def replay(scenario: dict, config: str, endpoint: str, token: str,
           run_id: str, out: Path) -> dict:
    sid = scenario["scenario_id"]
    raw = out / "raw" / config / f"{sid}.jsonl"
    completed = 0
    calls = 0
    try:
        for call_name, call in sorted(scenario["calls"].items()):
            modality = call.get("modality", "chat")
            if modality not in {"chat", "voice"}:
                raise ValueError(f"{call_name}: unsupported modality {modality!r}")
            call_date = call.get("call_date")
            if not call_date:
                raise ValueError(f"{call_name}: call_date is required for paired replay")
            input_mode = "asr_transcript" if modality == "voice" else "chat_teencode"
            call_id = str(uuid5(NAMESPACE_URL, f"{run_id}:{config}:{sid}:{call_name}"))
            from time import perf_counter
            began = perf_counter()
            session = _call(endpoint, "/sessions/start",
                            {"phone": scenario["customer_phone"], "config": config,
                             "call_id": call_id, "channel": modality,
                             "call_date": call_date}, token)
            brief_ms = round((perf_counter() - began) * 1000)
            brief = session.get("call_brief")
            previous_agent = ""
            for index, utterance in enumerate(call["customer_turns"], 1):
                if isinstance(utterance, dict):
                    from eval.run_eval import _utterance
                    utterance = _utterance(utterance, previous_agent)
                request_id = str(uuid5(NAMESPACE_URL,
                                       f"{run_id}:{config}:{sid}:{call_name}:{index}"))
                request_started_at = datetime.now(timezone.utc).isoformat()
                result = _call(endpoint, "/turn/text",
                               {"phone": scenario["customer_phone"], "call_id": call_id,
                                "config": config, "text": utterance,
                                "request_id": request_id, "input_mode": input_mode,
                                "tts_enabled": False}, token)
                previous_agent = result.get("agent_text", "")
                trace = _trace(result, run_id=run_id, scenario_id=sid,
                               call=call_name, turn=index, brief_ms=brief_ms,
                               brief=brief, customer_name=scenario.get("customer_name"),
                               call_date=call_date, channel=modality,
                               customer_input_mode=input_mode)
                trace["request_started_at_utc"] = request_started_at
                _append(raw, trace)
                completed += 1
            _call(endpoint, "/call/end", {"phone": scenario["customer_phone"],
                                           "call_id": call_id, "config": config}, token)
            calls += 1
        return {"config": config, "scenario_id": sid, "turns": completed,
                "calls": calls, "status": "complete"}
    except Exception as exc:
        return {"config": config, "scenario_id": sid, "turns": completed,
                "calls": calls, "status": "error", "error_type": type(exc).__name__,
                "error": str(exc)[:200]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--max-workers", type=int, default=4)
    parser.add_argument("--baseline-url", default="http://127.0.0.1:8002")
    parser.add_argument("--full-url", default="http://127.0.0.1:8003")
    args = parser.parse_args()
    out = ROOT / "reports/eval" / args.run_id
    if out.exists():
        raise ValueError("Run directory exists; use a new run ID to protect evidence")
    scenarios = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(
        args.dataset.glob("*.json")) if not p.name.startswith("_")]
    if not scenarios:
        raise ValueError("No scenarios")
    token = os.getenv("AGENT_API_TOKEN") or dotenv_values(ROOT / ".env").get(
        "AGENT_API_TOKEN")
    if not token:
        raise ValueError("AGENT_API_TOKEN missing")
    endpoints = {"baseline_no_memory": args.baseline_url, "full": args.full_url}
    environments = {arm: _environment(url, token) for arm, url in endpoints.items()}
    expected_databases = {"full": "telesale_eval_full",
                          "baseline_no_memory": "telesale_eval_baseline"}
    expected_profiles = {"full": "full", "baseline_no_memory": "baseline"}
    for arm, expected_database in expected_databases.items():
        if environments[arm].get("database_name") != expected_database:
            raise ValueError(f"{arm} API is not connected to its canonical evaluation database")
        if (environments[arm].get("runtime_profile") != expected_profiles[arm] or
                environments[arm].get("m1_eval_mode") is not True):
            raise ValueError(f"{arm} API does not have its required isolated runtime profile")
    if environments["full"]["database_fingerprint"] == environments[
            "baseline_no_memory"]["database_fingerprint"]:
        raise ValueError("Both arms must use different databases")
    for key in ("catalog_fingerprint", "catalog_count", "model_provider", "model_id",
                "policy_source_fingerprint", "rag_corpus_version", "rag_space_id",
                "rag_dense_ready"):
        if environments["full"][key] != environments["baseline_no_memory"][key]:
            raise ValueError(f"Paired environments differ in {key}")
    for arm, env in environments.items():
        if any(
                env[field] != 0 for field in ("live_call_count", "live_turn_count",
                                            "memory_session_count", "imported_customer_count")):
            raise ValueError(f"{arm} database already has live history")
    if not environments["full"]["rag_dense_ready"]:
        raise ValueError("Dense RAG is not ready")
    out.mkdir(parents=True)
    expected = sum(len(call["customer_turns"]) for item in scenarios
                   for call in item["calls"].values())
    manifest = {"run_id": args.run_id, "status": "running",
                "started_at": datetime.now(timezone.utc).isoformat(),
                "label_source": "automatic_rules_from_test_before_replay",
                "review_status": "unreviewed_proxy_only", "modality": "text",
                "scenarios": len(scenarios), "hard_scenarios": sum(bool(s.get("hard_case"))
                                                                for s in scenarios),
                "expected_turns_per_arm": expected,
                "initial_runtime_state_verified": True,
                "scenario_hashes": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                    for p in args.dataset.glob("*.json")},
                "environments": environments, "max_workers": args.max_workers}
    _write(out / "manifest.json", manifest)
    results = []
    with ThreadPoolExecutor(max_workers=args.max_workers) as pool:
        futures = [pool.submit(replay, scenario, arm, endpoint, token, args.run_id, out)
                   for scenario in scenarios for arm, endpoint in endpoints.items()]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            _write(out / "progress.json", {"finished_tasks": len(results),
                                           "total_tasks": len(futures),
                                           "completed_turns": {arm: sum(x["turns"] for x in results
                                                                       if x["config"] == arm)
                                                               for arm in endpoints},
                                           "errors": [x for x in results if x["status"] == "error"]})
            print(json.dumps({k: result[k] for k in ("config", "scenario_id", "turns", "status")}),
                  flush=True)
    manifest["status"] = "complete" if all(x["status"] == "complete" for x in results) else "partial"
    manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
    manifest["results"] = sorted(results, key=lambda x: (x["scenario_id"], x["config"]))
    _write(out / "manifest.json", manifest)
    for arm in endpoints:
        combined = out / f"{arm}.raw.jsonl"
        with combined.open("w", encoding="utf-8") as target:
            for path in sorted((out / "raw" / arm).glob("*.jsonl")):
                target.write(path.read_text(encoding="utf-8"))
    print(json.dumps({"status": manifest["status"], "run_id": args.run_id,
                      "completed_turns": {arm: sum(x["turns"] for x in results
                                                  if x["config"] == arm) for arm in endpoints}},
                     ensure_ascii=False))
    if manifest["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
