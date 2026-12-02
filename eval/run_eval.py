"""Replay reviewed customer turns through two live FastAPI instances.

The runner writes raw evidence. Buffered M1 responses use BTC's TTFT=Total
convention; independent question/claim/fact annotation remains required.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter, perf_counter_ns
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import httpx
from jsonschema import Draft202012Validator
from dotenv import load_dotenv
from src.memory.privacy import redact

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas/trace_log.schema.json"
REQUEST_TIMEOUT_SECONDS = float(os.getenv("EVAL_REQUEST_TIMEOUT_SECONDS", "420"))


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _has_execution_artifacts(path: Path) -> bool:
    """Preparation manifests may share the run directory before raw replay."""
    return any((path / name).exists() for name in (
        "manifest.json", "journal.jsonl", "full.raw.jsonl",
        "baseline_no_memory.raw.jsonl"))


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        output.flush()
        os.fsync(output.fileno())


def _load_scenarios(path: Path, *, smoke: bool) -> tuple[list[dict], dict]:
    files = sorted(p for p in path.glob("*.json") if not p.name.startswith("_"))
    if not files:
        raise ValueError("Scenario directory is empty")
    scenarios = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    ids = [s.get("scenario_id") for s in scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate scenario_id")
    if not smoke:
        hard = sum(bool(s.get("hard_case")) for s in scenarios)
        if len(scenarios) < 25 or hard < 5 or len(scenarios) - hard < 20:
            raise ValueError("Frozen M1 requires at least 20+5 reviewed scenarios")
    if any(not isinstance(s.get("customer_phone"), str) or not s.get("calls")
           for s in scenarios):
        raise ValueError("Scenario needs customer_phone and calls")
    if len({s["customer_phone"] for s in scenarios}) != len(scenarios):
        raise ValueError("Scenarios must have customer-disjoint phones")
    named_ids = [s["customer_id"] for s in scenarios if s.get("customer_id")]
    if len(named_ids) != len(set(named_ids)):
        raise ValueError("Scenarios must have customer-disjoint IDs")
    if any(call.get("seed_history") for s in scenarios for call in s["calls"].values()):
        raise ValueError("Live M1 replay builds Memory through calls; seed_history is forbidden")
    if not smoke:
        if any(s.get("review_status") != "approved" or not s.get("reviewed_by")
               or s.get("persona") in (None, "requires_review")
               for s in scenarios):
            raise ValueError("Frozen scenarios require explicit gold/replay review")
        for scenario in scenarios:
            calls = scenario.get("calls", {})
            if not 2 <= len(calls) <= 3:
                raise ValueError("Each M1 scenario needs 2-3 calls")
            if any(not call.get("customer_turns") or not call.get("success_if")
                   for call in calls.values()):
                raise ValueError("Each frozen call needs customer_turns and success_if")
            if any(call.get("replay_reviewed") is not True or any(
                    field not in call for field in (
                        "facts_established", "must_carry_over", "must_not_ask",
                        "ground_truth_facts")) for call in calls.values()):
                raise ValueError("Each frozen call needs reviewed BTC labels")
            _scenario_dates(scenario)
        manifest_path = path / "_manifest.json"
        if not manifest_path.exists():
            raise ValueError("Frozen manifest missing")
        lock = json.loads(manifest_path.read_text(encoding="utf-8"))
        actual = {p.name: _hash(p) for p in files}
        if actual != lock["scenarios"]:
            raise ValueError("Frozen scenario or Test split hash changed")
        if lock.get("source_test_sha256") and _hash(ROOT / "data/splits/test.json") != lock[
                "source_test_sha256"]:
            raise ValueError("Test split changed since scenario freeze")
    return scenarios, {p.name: _hash(p) for p in files}


def _call(endpoint: str, path: str, payload: dict, token: str,
          timeout: float = REQUEST_TIMEOUT_SECONDS) -> dict:
    with httpx.Client(base_url=endpoint, timeout=timeout) as client:
        response = client.post(path, json=payload, headers={"x-agent-token": token})
        if response.is_error:
            try:
                body = response.json()
            except ValueError:
                body = {}
            error = ((body.get("error") or body.get("detail"))
                     if isinstance(body, dict) else None)
            code = error.get("code") if isinstance(error, dict) else None
            if not isinstance(code, str) or not re.fullmatch(r"[A-Z0-9_]{1,64}", code):
                code = "API_ERROR"
            raise httpx.HTTPStatusError(
                f"HTTP {response.status_code} {code}", request=response.request,
                response=response)
        return response.json()


def _environment(endpoint: str, token: str) -> dict:
    with httpx.Client(base_url=endpoint, timeout=20) as client:
        response = client.get("/eval/environment", headers={"x-agent-token": token})
        response.raise_for_status()
        return response.json()


def _events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _scenario_dates(scenario: dict) -> list[str]:
    """Resolve the BTC call_date/days_later convention for date-safety checks."""
    current = date.fromisoformat(scenario.get("reference_date", "2026-10-15"))
    result = []
    for index, (name, call) in enumerate(sorted(scenario["calls"].items())):
        if call.get("call_date"):
            current = date.fromisoformat(call["call_date"])
        elif call.get("days_later") is not None:
            offset = call["days_later"]
            if type(offset) is not int or offset < 0:
                raise ValueError(f"{name}: days_later must be a nonnegative integer")
            current += timedelta(days=offset)
        elif index:
            raise ValueError(f"{name}: call_date or days_later required")
        result.append(current.isoformat())
    return result


def _scenario_call_dates(scenario: dict) -> dict[str, str]:
    return dict(zip(sorted(scenario["calls"]), _scenario_dates(scenario), strict=True))


def _session_start_payload(scenario: dict, call_name: str, config: str,
                           call_id: str) -> dict:
    call = scenario["calls"][call_name]
    modality = call.get("modality", "chat")
    if modality not in {"chat", "voice"}:
        raise ValueError(f"{call_name}: unsupported modality {modality!r}")
    return {"phone": scenario["customer_phone"], "config": config,
            "call_id": call_id, "channel": modality,
            "call_date": _scenario_call_dates(scenario)[call_name]}


def _input_mode(call: dict) -> str:
    return "asr_transcript" if call.get("modality") == "voice" else "chat_teencode"


def _safe(value: object, customer_name: str | None) -> object:
    value = redact(value)
    if isinstance(value, str) and customer_name:
        return value.replace(customer_name, "[CUSTOMER]")
    if isinstance(value, list):
        return [_safe(item, customer_name) for item in value]
    if isinstance(value, dict):
        return {key: _safe(item, customer_name) for key, item in value.items()}
    return value


def _trace(result: dict, *, run_id: str, scenario_id: str, call: str,
           turn: int, brief_ms: int | None, brief: dict | None = None,
           brief_started_ns: int | None = None, brief_completed_ns: int | None = None,
           customer_name: str | None = None, call_date: str | None = None,
           channel: str | None = None, customer_input_mode: str | None = None) -> dict:
    mapping = {
        "catalog_search": "catalog.search", "inventory_check": "inventory.check",
        "crm_get_customer": "crm.get_customer", "order_create": "order.create",
        "order_status": "order.status", "handoff_create": "handoff.transfer",
        "policy_search": "rag.search_policy", "pricing_get_quote": "pricing.get_quote",
        "pricing_quote_order": "pricing.quote_order", "order_update": "order.update",
    }
    tool_calls = []
    for event in result.get("tool_calls", []):
        name = event.get("name")
        if name in mapping:
            tool_calls.append({"name": mapping[name],
                               "args": _safe(event.get("args", {}), customer_name),
                               "result": _safe(event.get("result"), customer_name)})
    metrics = result.get("metrics", {})
    memory_writes = None
    write_events = [event.get("result", {}).get("memory_writes")
                    for event in result.get("tool_calls", [])
                    if event.get("mcp_server") == "memory"
                    and isinstance(event.get("result"), dict)
                    and "memory_writes" in event["result"]]
    if write_events:
        memory_writes = [write for group in write_events if isinstance(group, list)
                         for write in group]
    return {
        "run_id": run_id, "config": result["config"], "scenario_id": scenario_id,
        "call": call, "turn": turn, "call_date": call_date, "channel": channel,
        "customer_input_mode": customer_input_mode,
        "customer_text": _safe(result.get("customer_text", ""), customer_name),
        "agent_text": _safe(result.get("agent_text", ""), customer_name),
        "questions": None, "claims": None, "facts_used": None,
        "tool_calls": tool_calls,
        "memory_events": [
            {"name": x.get("name"), "transport": x.get("transport"),
             "mcp_server": x.get("mcp_server"), "mcp_tool": x.get("mcp_tool"),
             "result": _safe(x.get("result"), customer_name)}
            for x in result.get("tool_calls", []) if x.get("mcp_server") == "memory"],
        "memory_writes": _safe(memory_writes, customer_name),
        "call_brief": brief,
        # BTC latency guide, section 7: when the backend response is buffered,
        # TTFT equals Total. Provider SSE first-text timing is diagnostic only.
        "latency": {"ttft_ms": metrics.get("chat_total_latency_ms"),
                    "total_ms": metrics.get("chat_total_latency_ms"),
                    "ttfa_ms": metrics.get("voice_ttfa_ms"),
                    "request_start_monotonic_ns": metrics.get("request_start_monotonic_ns"),
                    "first_provider_text_monotonic_ns": metrics.get(
                        "first_provider_text_monotonic_ns"),
                    "provider_first_text_ms": metrics.get("chat_ttft_ms"),
                    "completion_monotonic_ns": metrics.get("completion_monotonic_ns"),
                    "client_request_total_ms": metrics.get("client_request_total_ms"),
                    "call_brief_request_start_monotonic_ns": brief_started_ns,
                    "call_brief_completion_monotonic_ns": brief_completed_ns,
                    "streaming_transport": metrics.get("response_transport", "buffered_json")},
        "call_brief_latency_ms": brief_ms if turn == 1 else None,
        "annotation_status": "needs_independent_review",
    }


def _utterance(spec: object, previous_agent: str) -> str:
    if isinstance(spec, str):
        return spec
    if isinstance(spec, dict) and isinstance(spec.get("if_agent_contains"), str):
        if spec["if_agent_contains"].casefold() in previous_agent.casefold():
            text = spec.get("text")
        else:
            text = spec.get("else_text")
        if isinstance(text, str) and text.strip():
            return text
    raise ValueError("Conditional customer turn has no reviewed matching response")


def execute(args: argparse.Namespace) -> None:
    load_dotenv(ROOT / ".env", override=False)
    scenarios, hashes = _load_scenarios(args.dataset, smoke=args.smoke)
    if set(args.configs) != {"baseline_no_memory", "full"}:
        raise ValueError("A paired run requires both baseline_no_memory and full")
    if args.baseline_url.rstrip("/") == args.full_url.rstrip("/"):
        raise ValueError("Use separate API instances")
    token = os.getenv("AGENT_API_TOKEN")
    if not token:
        raise ValueError("AGENT_API_TOKEN missing")
    environments = {name: _environment(url, token) for name, url in (
        ("baseline_no_memory", args.baseline_url), ("full", args.full_url))}
    if environments["full"]["database_fingerprint"] == environments[
            "baseline_no_memory"]["database_fingerprint"]:
        raise ValueError("Both API instances point to the same database")
    if environments["full"]["catalog_fingerprint"] != environments[
            "baseline_no_memory"]["catalog_fingerprint"]:
        raise ValueError("Catalog snapshots differ")
    if not environments["full"]["catalog_count"]:
        raise ValueError("Evaluation catalog is empty")
    for field in ("model_provider", "model_id", "policy_source_fingerprint",
                  "business_date_mode", "rag_corpus_version", "rag_space_id",
                  "rag_dense_ready"):
        if environments["full"][field] != environments["baseline_no_memory"][field]:
            raise ValueError(f"Paired environments differ in {field}")
    if not environments["full"]["rag_corpus_version"] or not environments["full"][
            "rag_dense_ready"]:
        raise ValueError("Evaluation RAG corpus is not active and dense-ready")
    if not args.resume:
        for name, environment in environments.items():
            for field in ("live_call_count", "live_turn_count",
                          "imported_customer_count", "memory_session_count"):
                if environment.get(field) != 0:
                    raise ValueError(f"{name}: evaluation DB is not fresh ({field})")
    run_id = args.run_id or datetime.now(timezone.utc).strftime("m1-%Y%m%dT%H%M%SZ")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("Invalid run ID")
    out = ROOT / "reports/eval" / run_id
    if out.exists() and _has_execution_artifacts(out) and not args.resume:
        raise ValueError("Run directory exists; use --resume with same inputs")
    out.mkdir(parents=True, exist_ok=True)
    journal = out / "journal.jsonl"
    previous = _events(journal)
    completed = {(x["config"], x["scenario_id"], x["call"], x.get("turn"), x["event"])
                 for x in previous}
    started = {(x["config"], x["scenario_id"], x["call"], x.get("turn"))
               for x in previous if x["event"] == "turn_started"}
    finished = {(x["config"], x["scenario_id"], x["call"], x.get("turn"))
                for x in previous if x["event"] == "turn_completed"}
    if started - finished:
        raise ValueError("A prior turn has unknown outcome; reconcile DB before resume")
    manifest_path = out / "manifest.json"
    manifest = {
        "run_id": run_id, "round": args.round, "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": subprocess.run(["git", "-c",
                                      f"safe.directory={ROOT.as_posix()}",
                                      "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                     text=True).stdout.strip(),
        "scenario_hashes": hashes, "trace_schema_hash": _hash(SCHEMA),
        "evaluator_hash": _hash(ROOT / "eval/reference_eval.py"),
        "test_split_hash": _hash(ROOT / "data/splits/test.json")
        if (ROOT / "data/splits/test.json").exists() else None,
        "hardware": {"platform": platform.platform(),
                     "processor": platform.processor()},
        "environments": environments,
        "endpoints": {k: urlsplit(v)._replace(path="", query="", fragment="").geturl()
                      for k, v in (("baseline_no_memory", args.baseline_url),
                                   ("full", args.full_url))},
        "expected_turns_per_config": sum(len(c.get("customer_turns_asr")
                                             or c.get("customer_turns", []))
                                         for s in scenarios for c in s["calls"].values()),
        "expected_scenarios": len(scenarios),
        "historical_call_dates": sorted({
            day for scenario in scenarios for day in _scenario_dates(scenario)
            if day != date.today().isoformat()}),
        "annotation": "pending", "scoring": "blocked",
        "request_timeout_seconds": REQUEST_TIMEOUT_SECONDS,
    }
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        stable = ("database_fingerprint", "catalog_fingerprint", "catalog_count",
                  "model_provider", "model_id", "policy_source_fingerprint",
                  "business_date_mode", "rag_corpus_version", "rag_space_id",
                  "rag_dense_ready")
        if old["scenario_hashes"] != hashes or any(
                old["environments"][arm][field] != environments[arm][field]
                for arm in ("full", "baseline_no_memory") for field in stable):
            raise ValueError("Resume inputs or databases changed")
        manifest["environments"] = old["environments"]
        manifest["started_at"] = old["started_at"]
    _write(manifest_path, manifest)
    errors = []
    try:
        for config in args.configs:
            endpoint = args.full_url if config == "full" else args.baseline_url
            raw = out / f"{config}.raw.jsonl"
            for scenario in scenarios:
                sid, phone = scenario["scenario_id"], scenario["customer_phone"]
                for call_name, spec in sorted(scenario["calls"].items()):
                    call_id = str(uuid5(NAMESPACE_URL, f"{run_id}:{config}:{sid}:{call_name}"))
                    key = (config, sid, call_name)
                    if (*key, None, "call_ended") in completed:
                        continue
                    if (*key, None, "call_started") not in completed:
                        brief_started_ns = perf_counter_ns()
                        session = _call(endpoint, "/sessions/start",
                                        _session_start_payload(scenario, call_name,
                                                               config, call_id), token)
                        brief_completed_ns = perf_counter_ns()
                        brief_ms = round((brief_completed_ns - brief_started_ns) / 1_000_000)
                        brief = _safe(session.get("call_brief"), scenario.get(
                            "customer_name"))
                        _append(journal, {"event": "call_started", "config": config,
                                          "scenario_id": sid, "call": call_name,
                                          "call_id": call_id, "brief_ms": brief_ms,
                                          "brief_started_ns": brief_started_ns,
                                          "brief_completed_ns": brief_completed_ns,
                                          "brief": brief})
                    else:
                        old_call = next(x for x in previous
                                        if (x["config"], x["scenario_id"], x["call"],
                                            x["event"]) == (*key, "call_started"))
                        brief_ms, brief = old_call["brief_ms"], old_call["brief"]
                        brief_started_ns = old_call.get("brief_started_ns")
                        brief_completed_ns = old_call.get("brief_completed_ns")
                    turns = spec.get("customer_turns_asr") or spec["customer_turns"]
                    existing_rows = {
                        row["turn"]: row for row in _events(raw)
                        if row.get("scenario_id") == sid and row.get("call") == call_name}
                    previous_agent = ""
                    for index, turn_spec in enumerate(turns, 1):
                        if (*key, index) in finished:
                            previous_agent = existing_rows[index]["agent_text"]
                            continue
                        utterance = _utterance(turn_spec, previous_agent)
                        _append(journal, {"event": "turn_started", "config": config,
                                          "scenario_id": sid, "call": call_name,
                                          "turn": index})
                        request_id = str(uuid5(NAMESPACE_URL,
                                               f"{run_id}:{config}:{sid}:{call_name}:{index}"))
                        request_started = perf_counter()
                        result = _call(endpoint, "/turn/text",
                                       {"phone": phone, "call_id": call_id, "config": config,
                                        "text": utterance, "request_id": request_id,
                                        "input_mode": _input_mode(spec),
                                        "tts_enabled": False}, token)
                        result.setdefault("metrics", {})["client_request_total_ms"] = round(
                            (perf_counter() - request_started) * 1000)
                        previous_agent = result.get("agent_text", "")
                        _append(raw, _trace(result, run_id=run_id, scenario_id=sid,
                                            call=call_name, turn=index, brief_ms=brief_ms,
                                            brief=brief, customer_name=scenario.get(
                                                "customer_name"),
                                            brief_started_ns=brief_started_ns,
                                            brief_completed_ns=brief_completed_ns,
                                            call_date=_scenario_call_dates(scenario)[call_name],
                                            channel=spec.get("modality", "chat"),
                                            customer_input_mode=_input_mode(spec)))
                        _append(journal, {"event": "turn_completed", "config": config,
                                          "scenario_id": sid, "call": call_name,
                                          "turn": index})
                    _call(endpoint, "/call/end", {"phone": phone, "call_id": call_id,
                                                   "config": config}, token)
                    _append(journal, {"event": "call_ended", "config": config,
                                      "scenario_id": sid, "call": call_name})
    except (httpx.HTTPError, ValueError) as exc:
        errors.append({"type": type(exc).__name__, "message": str(exc)[:300]})
    manifest["status"] = "needs_reconciliation" if errors else "needs_annotation"
    manifest["errors"] = errors
    manifest["completed_turns"] = {config: sum(
        x["event"] == "turn_completed" and x["config"] == config
        for x in _events(journal)) for config in args.configs}
    ended = {(event["config"], event["scenario_id"], event["call"])
             for event in _events(journal) if event["event"] == "call_ended"}
    manifest["completed_scenarios"] = {
        config: sum(all((config, scenario["scenario_id"], call_name) in ended
                        for call_name in scenario["calls"])
                    for scenario in scenarios)
        for config in args.configs}
    manifest["timeouts"] = sum(error["type"].endswith("Timeout") for error in errors)
    _write(manifest_path, manifest)
    _write(out / "coverage.json", {"expected_turns_per_config":
                                   manifest["expected_turns_per_config"],
                                   "completed_turns": manifest["completed_turns"],
                                   "errors": errors})
    with (out / "error_cases.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=["type", "message"])
        writer.writeheader()
        writer.writerows(errors)
    _write(out / "latency.json", {"status": "pending_review",
                                  "reason": "TTFT unavailable on non-streaming paths"})
    (out / "report.md").write_text(
        "# M1 execution\n\nRaw live traces are in `*.raw.jsonl`. "
        "Independent question, claim, fact-use annotation and true TTFT are required "
        "before BTC schema validation and scoring.\n", encoding="utf-8")
    print(json.dumps({"run_id": run_id, "status": manifest["status"],
                      "completed_turns": manifest["completed_turns"],
                      "errors": errors}, ensure_ascii=False))
    if errors:
        raise SystemExit(2)


def export_reviewed(args: argparse.Namespace) -> None:
    """Combine raw evidence with independently reviewed labels into BTC TraceLog."""
    if args.smoke or not args.run_id:
        raise ValueError("Reviewed export requires an official run ID")
    scenarios, hashes = _load_scenarios(args.dataset, smoke=False)
    memory_expectations = {(s["scenario_id"], name)
                           for s in scenarios for name, call in s["calls"].items()
                           if "memory_expectation" in call}
    out = ROOT / "reports/eval" / args.run_id
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    if manifest["scenario_hashes"] != hashes or manifest.get("status") != "needs_annotation":
        raise ValueError("Raw run is incomplete or scenario hashes changed")
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    prepared: dict[str, list[dict]] = {}
    keys = ("scenario_id", "call", "turn")
    for config in ("full", "baseline_no_memory"):
        target = out / f"{config}.jsonl"
        if target.exists():
            raise ValueError(f"Reviewed trace already exists: {target.name}")
        raw = _events(out / f"{config}.raw.jsonl")
        reviews = _events(out / "annotations" / f"{config}.jsonl")
        if len(raw) != manifest["expected_turns_per_config"]:
            raise ValueError(f"{config}: raw turn coverage incomplete")
        review_by_key = {tuple(r.get(k) for k in keys): r for r in reviews}
        raw_keys = {tuple(r.get(k) for k in keys) for r in raw}
        if (len(review_by_key) != len(reviews) or len(raw_keys) != len(raw)
                or set(review_by_key) != raw_keys):
            raise ValueError(f"{config}: annotation keys differ from raw turns")
        lines = []
        for row in raw:
            review = review_by_key[tuple(row[k] for k in keys)]
            if review.get("config") != config or not review.get("annotation_reviewed_by"):
                raise ValueError("Each annotation needs config and reviewer")
            if any(not isinstance(review.get(field), list)
                   for field in ("questions", "facts_used", "claims")):
                raise ValueError("Questions, facts_used and claims need reviewed arrays")
            if ((row["scenario_id"], row["call"]) in memory_expectations
                    and not isinstance(review.get("memory_writes"), list)):
                raise ValueError("Memory expectation needs reviewed memory_writes")
            if redact(review) != review:
                raise ValueError("Annotation contains unmasked private data")
            line = {**row, "questions": review["questions"],
                    "facts_used": review["facts_used"], "claims": review["claims"],
                    "annotation_reviewed_by": review["annotation_reviewed_by"],
                    "annotation_status": "reviewed"}
            if "memory_writes" in review:
                line["memory_writes"] = review["memory_writes"]
            if line["latency"].get("total_ms") is None:
                value = review.get("total_ms")
                if (type(value) is not int or value < 0
                        or not review.get("total_ms_evidence")):
                    raise ValueError(f"{config}: total_ms needs measured evidence")
                line["latency"]["total_ms"] = value
            if line["latency"].get("streaming_transport") == "buffered_json":
                # BTC non-streaming rule: TTFT is the measured total response time.
                line["latency"]["ttft_ms"] = line["latency"]["total_ms"]
            elif line["latency"].get("ttft_ms") is None:
                value = review.get("ttft_ms")
                if (type(value) is not int or value < 0
                        or not review.get("ttft_ms_evidence")):
                    raise ValueError(f"{config}: ttft_ms needs measured evidence")
                line["latency"]["ttft_ms"] = value
            validator.validate(line)
            lines.append(line)
        prepared[config] = lines
    for config, lines in prepared.items():
        target = out / f"{config}.jsonl"
        with target.open("x", encoding="utf-8") as output:
            for line in lines:
                output.write(json.dumps(line, ensure_ascii=False) + "\n")
    manifest["annotation"] = "reviewed_trace_exported"
    manifest["annotation_hashes"] = {
        config: _hash(out / "annotations" / f"{config}.jsonl")
        for config in prepared}
    manifest["raw_trace_hashes"] = {
        config: _hash(out / f"{config}.raw.jsonl") for config in prepared}
    manifest["btc_trace_hashes"] = {
        config: _hash(out / f"{config}.jsonl") for config in prepared}
    _write(out / "manifest.json", manifest)
    print(json.dumps({"status": "btc_trace_exported", "run_id": args.run_id,
                      "rows_per_config": len(prepared["full"])}, ensure_ascii=False))


def _reference_rows_with_warmup_excluded(rows: list[dict], warmup: int = 3) -> list[dict]:
    """Copy rows for the locked evaluator, nulling latency in first N turns.

    The evaluator omits null latency values but has no warm-up parameter. The
    reviewed source trace remains intact; this derived input implements the
    BTC first-three-turn rule once, without altering labels or behavior evidence.
    """
    derived = []
    for index, row in enumerate(rows):
        item = dict(row)
        if index < warmup:
            latency = dict(row.get("latency") or {})
            for field in ("ttft_ms", "total_ms", "ttfa_ms"):
                latency[field] = None
            item["latency"] = latency
            item["call_brief_latency_ms"] = None
        derived.append(item)
    return derived


def _write_reference_input(path: Path, rows: list[dict], warmup: int = 3) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        for row in _reference_rows_with_warmup_excluded(rows, warmup):
            output.write(json.dumps(row, ensure_ascii=False) + "\n")


def score(args: argparse.Namespace) -> None:
    if args.smoke:
        raise ValueError("Smoke traces cannot be scored as official M1")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", args.run_id):
        raise ValueError("Invalid run ID")
    scenarios, hashes = _load_scenarios(args.dataset, smoke=False)
    out = ROOT / "reports/eval" / args.run_id
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    if manifest["scenario_hashes"] != hashes:
        raise ValueError("Frozen scenarios changed since execution")
    if not manifest.get("btc_trace_hashes") or any(
            _hash(out / f"{config}.jsonl") != manifest["btc_trace_hashes"].get(config)
            for config in ("full", "baseline_no_memory")):
        raise ValueError("Reviewed BTC traces changed since export")
    if manifest.get("historical_call_dates") and manifest["environments"]["full"].get(
            "business_date_mode") != "scenario":
        raise ValueError("Live backend uses wall-clock business dates; historical gold "
                         "cannot be scored until scenario-date tools are implemented")
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    expected = manifest["expected_turns_per_config"]
    latency_by_config = {}
    for config in ("full", "baseline_no_memory"):
        path = out / f"{config}.jsonl"
        rows = _events(path)
        if len(rows) != expected:
            raise ValueError(f"{config}: trace coverage {len(rows)}/{expected}")
        expected_keys = {(scenario["scenario_id"], call_name, i)
                         for scenario in scenarios
                         for call_name, call in scenario["calls"].items()
                         for i in range(1, len(call.get("customer_turns_asr")
                                               or call["customer_turns"]) + 1)}
        actual_keys = {(row.get("scenario_id"), row.get("call"), row.get("turn"))
                       for row in rows}
        if actual_keys != expected_keys or len(actual_keys) != len(rows):
            raise ValueError(f"{config}: missing or repeated scenario turns")
        for row in rows:
            validator.validate(row)
            if not row.get("annotation_reviewed_by"):
                raise ValueError("Independent trace annotation is required")
        measured = rows[3:]
        latency_by_config[config] = {}
        for name, values in (
            ("ttft_ms", [r["latency"]["ttft_ms"] for r in measured]),
            ("total_ms", [r["latency"]["total_ms"] for r in measured]),
            ("call_brief_ms", [r["call_brief_latency_ms"] for r in measured
                               if r.get("call_brief_latency_ms") is not None]),
        ):
            if any(not isinstance(v, int) or v < 0 for v in values):
                raise ValueError(f"{config}: invalid {name}")
            ordered = sorted(values)
            latency_by_config[config][name] = {
                "n": len(ordered),
                "p50": statistics.median(ordered) if ordered else None,
                "p95": ordered[math.ceil(0.95 * len(ordered)) - 1] if ordered else None,
                "max": ordered[-1] if ordered else None,
            }
        if len(measured) < 100:
            raise ValueError(f"{config}: need 100 measured turns after 3 warm-up")
    reference_full = out / "reference_input_full.jsonl"
    reference_baseline = out / "reference_input_baseline_no_memory.jsonl"
    _write_reference_input(reference_full, _events(out / "full.jsonl"), 3)
    _write_reference_input(reference_baseline, _events(out / "baseline_no_memory.jsonl"), 3)
    command = [sys.executable, str(ROOT / "eval/reference_eval.py"),
               "--scenarios", str(args.dataset), "--trace", str(reference_full),
               "--baseline", str(reference_baseline),
               "--out", str(out / "reference_score.json")]
    subprocess.run(command, cwd=ROOT, check=True)
    _write(out / "latency.json", {"warmup_excluded": 3, "configs": latency_by_config})
    result = json.loads((out / "reference_score.json").read_text(encoding="utf-8"))
    metrics = ("repeat_question_rate", "context_carryover_rate",
               "task_success_rate")
    with (out / "comparison.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["metric", "baseline_no_memory", "full"])
        for metric in metrics:
            writer.writerow([metric, result["baseline"][metric]["value"],
                             result["system"][metric]["value"]])
        writer.writerow(["price_promotion_hallucination_rate",
                         result["baseline"]["hallucination_rate"][
                             "price_promo_only"]["value"],
                         result["system"]["hallucination_rate"][
                             "price_promo_only"]["value"]])
    (out / "report.md").write_text(
        "# M1 paired evaluation\n\n"
        f"Run: `{args.run_id}`. Scored {len(scenarios)} frozen scenarios with "
        "the locked BTC reference evaluator. See `comparison.csv` and "
        "`reference_score.json`. Fact values, claim sources and ASR results "
        "still require the separate manual/audio audit described in RUN_M1.md.\n",
        encoding="utf-8")
    manifest["status"] = "scored"
    manifest["scoring"] = "reference_eval"
    _write(out / "manifest.json", manifest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--configs", nargs="+", default=["baseline_no_memory", "full"])
    parser.add_argument("--round", type=int, default=0)
    parser.add_argument("--run-id")
    parser.add_argument("--baseline-url", default=os.getenv("EVAL_BASELINE_URL"))
    parser.add_argument("--full-url", default=os.getenv("EVAL_FULL_URL"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--smoke", action="store_true",
                        help="Replay unreviewed sample in fresh DBs; output is not scored")
    parser.add_argument("--export-reviewed", action="store_true",
                        help="Merge raw turns with reviewed annotation JSONL into BTC TraceLog")
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    if args.export_reviewed:
        export_reviewed(args)
    elif args.score_only:
        if not args.run_id:
            parser.error("--score-only requires --run-id")
        score(args)
    else:
        if not args.baseline_url or not args.full_url:
            parser.error("Set EVAL_BASELINE_URL and EVAL_FULL_URL")
        execute(args)


if __name__ == "__main__":
    main()
