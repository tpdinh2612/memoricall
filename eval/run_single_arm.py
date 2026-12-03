"""Run one evaluation arm sequentially and save raw evidence without scoring."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

import httpx
from dotenv import load_dotenv

from eval import run_eval as paired
from eval.kaggle_dataset_loader import load_runtime_scenarios


def run(dataset: Path, arm: str, api_url: str, run_id: str, output: Path,
        *, smoke: bool = False, runtime_only: bool = False,
        timeout: float = 420.0) -> dict:
    if arm not in {"baseline_no_memory", "full"}:
        raise ValueError("arm must be baseline_no_memory or full")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("Invalid run ID")
    load_dotenv(paired.ROOT / ".env", override=False)
    token = os.getenv("AGENT_API_TOKEN")
    if not token:
        raise ValueError("AGENT_API_TOKEN missing")
    if runtime_only:
        scenarios, hashes = load_runtime_scenarios(dataset)
    else:
        scenarios, hashes = paired._load_scenarios(dataset, smoke=smoke)
    environment = paired._environment(api_url, token)
    expected_database = ("telesale_eval_full" if arm == "full"
                         else "telesale_eval_baseline")
    expected_profile = "full" if arm == "full" else "baseline"
    if environment.get("database_name") != expected_database:
        raise ValueError("API is not connected to the canonical database for this arm")
    if (environment.get("runtime_profile") != expected_profile or
            environment.get("m1_eval_mode") is not True):
        raise ValueError("API runtime profile does not match the selected evaluation arm")
    if not environment.get("catalog_count") or not environment.get("rag_dense_ready"):
        raise ValueError("The arm is missing catalog or dense RAG data")
    if not smoke:
        for field in ("live_call_count", "live_turn_count", "imported_customer_count",
                      "memory_session_count"):
            if environment.get(field) != 0:
                raise ValueError(f"Evaluation DB is not clean ({field})")
    output.mkdir(parents=True, exist_ok=False)
    journal = output / "journal.jsonl"
    raw = output / f"{arm}.raw.jsonl"
    manifest = {
        "run_id": run_id, "arm": arm, "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "scenario_hashes": hashes, "environment": environment,
        "expected_scenarios": len(scenarios),
        "expected_calls": sum(len(s["calls"]) for s in scenarios),
        "expected_turns": sum(len(c.get("customer_turns_asr") or c.get("customer_turns", []))
                              for s in scenarios for c in s["calls"].values()),
        "annotation": "pending", "scoring": "blocked_until_reviewed",
    }
    paired._write(output / "run_manifest.json", manifest)
    error = None
    try:
        for scenario in scenarios:
            sid, phone = scenario["scenario_id"], scenario["customer_phone"]
            for call_name, spec in sorted(scenario["calls"].items()):
                call_id = str(uuid5(NAMESPACE_URL, f"{run_id}:{arm}:{sid}:{call_name}"))
                start_ns = __import__("time").perf_counter_ns()
                session = paired._call(api_url, "/sessions/start", paired._session_start_payload(
                    scenario, call_name, arm, call_id), token, timeout=timeout)
                end_ns = __import__("time").perf_counter_ns()
                brief = paired._safe(session.get("call_brief"), scenario.get("customer_name"))
                brief_ms = round((end_ns - start_ns) / 1_000_000)
                paired._append(journal, {"event": "call_started", "scenario_id": sid,
                                         "call": call_name})
                previous_agent = ""
                turns = spec.get("customer_turns_asr") or spec["customer_turns"]
                for index, turn_spec in enumerate(turns, 1):
                    utterance = paired._utterance(turn_spec, previous_agent)
                    paired._append(journal, {"event": "turn_started", "scenario_id": sid,
                                             "call": call_name, "turn": index})
                    request_id = str(uuid5(NAMESPACE_URL,
                                           f"{run_id}:{arm}:{sid}:{call_name}:{index}"))
                    request_started = perf_counter()
                    result = paired._call(api_url, "/turn/text", {
                        "phone": phone, "call_id": call_id, "config": arm,
                        "text": utterance, "request_id": request_id,
                        "input_mode": paired._input_mode(spec), "tts_enabled": False,
                    }, token, timeout=timeout)
                    result.setdefault("metrics", {})["client_request_total_ms"] = round(
                        (perf_counter() - request_started) * 1000)
                    previous_agent = result.get("agent_text", "")
                    paired._append(raw, paired._trace(
                        result, run_id=run_id, scenario_id=sid, call=call_name, turn=index,
                        brief_ms=brief_ms, brief=brief,
                        customer_name=scenario.get("customer_name"),
                        brief_started_ns=start_ns, brief_completed_ns=end_ns,
                        call_date=paired._scenario_call_dates(scenario)[call_name],
                        channel=spec.get("modality", "chat"),
                        customer_input_mode=paired._input_mode(spec)))
                    paired._append(journal, {"event": "turn_completed", "scenario_id": sid,
                                             "call": call_name, "turn": index})
                paired._call(api_url, "/call/end", {"phone": phone, "call_id": call_id,
                            "config": arm}, token, timeout=timeout)
                paired._append(journal, {"event": "call_ended", "scenario_id": sid,
                                         "call": call_name})
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        error = {"type": type(exc).__name__, "message": str(exc)[:240]}
    completed_turns = sum(1 for row in paired._events(journal)
                          if row.get("event") == "turn_completed")
    manifest["status"] = "needs_reconciliation" if error else "needs_annotation"
    manifest["completed_turns"] = completed_turns
    manifest["error"] = error
    paired._write(output / "run_manifest.json", manifest)
    paired._write(output / "coverage.json", {
        "expected_scenarios": manifest["expected_scenarios"],
        "expected_calls": manifest["expected_calls"],
        "expected_turns": manifest["expected_turns"],
        "completed_turns": completed_turns,
    })
    if error:
        raise RuntimeError(f"Arm stopped with {error['type']}; inspect journal before retry")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--arm", choices=("baseline_no_memory", "full"), required=True)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=420.0)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--runtime-only", action="store_true",
                        help="Load label-free replay inputs; never requires or reads scoring gold")
    args = parser.parse_args()
    print(json.dumps(run(args.dataset, args.arm, args.api_url, args.run_id,
                         args.output, smoke=args.smoke, runtime_only=args.runtime_only,
                         timeout=args.timeout),
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
