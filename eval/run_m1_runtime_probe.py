"""Exercise live PostgreSQL-backed Memory using synthetic, non-PII turns.

Requires an already prepared run whose two servers are active. The selected
public-sample identity is used only to bind local database rows; it is never
included in synthetic customer text, provider prompts, logs, or this artifact.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo

from src.rag.config import ROOT


def _call(client: httpx.Client, token: str, path: str, payload: dict) -> dict:
    response = client.post(path, json=payload, headers={"x-agent-token": token})
    if response.is_error:
        try:
            body = response.json()
        except ValueError:
            body = {}
        error = body.get("detail") if isinstance(body, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        raise RuntimeError(f"{path}:HTTP_{response.status_code}:{code or 'API_ERROR'}")
    return response.json()


def _open_call(client: httpx.Client, token: str, phone: str, config: str) -> str:
    call_id = str(uuid4())
    _call(client, token, "/sessions/start", {
        "phone": phone, "config": config, "call_id": call_id,
        "channel": "chat", "call_date": "2026-12-02",
    })
    return call_id


def _turn(client: httpx.Client, token: str, phone: str, call_id: str,
          config: str, text: str, turn_no: int) -> dict:
    return _call(client, token, "/turn/text", {
        "phone": phone, "call_id": call_id, "config": config, "text": text,
        "request_id": str(uuid4()), "input_mode": "text", "tts_enabled": False,
    })


def _end(client: httpx.Client, token: str, phone: str, call_id: str,
         config: str) -> None:
    _call(client, token, "/call/end", {
        "phone": phone, "call_id": call_id, "config": config,
    })


def _memory_events(result: dict) -> list[dict]:
    events = []
    for item in result.get("tool_calls", []):
        if item.get("mcp_server") != "memory":
            continue
        data = item.get("result") or {}
        writes = data.get("memory_writes")
        events.append({"tool": item.get("mcp_tool"), "status": data.get("status"),
                       "memory_skipped": data.get("memory_skipped"),
                       "writes": [{k: w.get(k) for k in ("key", "value", "op")}
                                  for w in writes] if isinstance(writes, list) else None})
    return events


def _turn_evidence(result: dict) -> dict:
    metrics = result.get("metrics", {})
    total = metrics.get("chat_total_latency_ms")
    return {"status": "completed", "provider": result.get("provider"),
            "model": result.get("model"), "agent_text": result.get("agent_text"),
            "tool_names": [x.get("name") for x in result.get("tool_calls", [])],
            "memory_events": _memory_events(result),
            "latency": {"ttft_ms": total, "total_ms": total,
                        "provider_first_text_ms": metrics.get("chat_ttft_ms"),
                        "transport": "buffered_json",
                        "request_start_monotonic_ns": metrics.get(
                            "request_start_monotonic_ns"),
                        "completion_monotonic_ns": metrics.get(
                            "completion_monotonic_ns")}}


def _db_evidence(url: str, phone: str) -> dict:
    with psycopg.connect(url) as conn:
        facts = conn.execute("""
            SELECT fact_key,fact_value FROM live_customer_facts
            WHERE phone=%s ORDER BY fact_key
        """, (phone,)).fetchall()
        calls = conn.execute("""
            SELECT count(*),count(*) FILTER (WHERE ended_at IS NOT NULL)
            FROM live_calls WHERE phone=%s
        """, (phone,)).fetchone()
        turns = conn.execute("""
            SELECT count(*) FROM live_turns t JOIN live_calls c USING(call_id)
            WHERE c.phone=%s
        """, (phone,)).fetchone()[0]
        sessions = conn.execute("""
            SELECT count(*) FROM memory.sessions s
            JOIN memory.customers c ON c.namespace_id=s.namespace_id
                                     AND c.customer_id=s.customer_id
            JOIN memory.customer_identities i ON i.namespace_id=c.namespace_id
                                              AND i.customer_id=c.customer_id
            WHERE i.kind='phone' AND i.value=%s
        """, (phone,)).fetchone()[0]
    return {"call_count": calls[0], "ended_call_count": calls[1], "turn_count": turns,
            "fact_values": {key: value for key, value in facts},
            "memory_session_count": sessions}


def run(run_id: str) -> dict:
    values = dotenv_values(ROOT / ".env")
    if not values.get("DATABASE_URL") or not values.get("AGENT_API_TOKEN"):
        raise RuntimeError("DATABASE_URL or AGENT_API_TOKEN missing")
    sample = json.loads((ROOT / "test_set/public_sample/SAMPLE-01.json").read_text(
        encoding="utf-8"))
    phone = sample["customer_phone"]  # local identity binding only
    manifest = json.loads((ROOT / "reports/eval" / run_id / "dbs.json").read_text(
        encoding="utf-8"))
    endpoints = {"baseline_no_memory": "http://127.0.0.1:8001", "full": "http://127.0.0.1:8002"}
    dbs = {"baseline_no_memory": manifest["databases"]["base"],
           "full": manifest["databases"]["full"]}
    report: dict = {"run_id": run_id, "status": "running", "arms": {}}
    output = ROOT / "reports/eval" / run_id / "runtime_integration.json"

    for config in ("baseline_no_memory", "full"):
        evidence = {"single_turn": None, "same_call_followup": None,
                    "cross_call_retrieval": None, "supersession": None,
                    "postgres": None}
        client = httpx.Client(base_url=endpoints[config], timeout=180)
        token = values["AGENT_API_TOKEN"]
        call1 = _open_call(client, token, phone, config)
        first = _turn(client, token, phone, call1, config,
                      "Phòng ngủ của tôi rộng 25 mét vuông, ngân sách khoảng 5 triệu.", 1)
        evidence["single_turn"] = _turn_evidence(first)
        second = _turn(client, token, phone, call1, config,
                       "Vậy phòng tôi vừa nói rộng bao nhiêu mét vuông?", 2)
        evidence["same_call_followup"] = _turn_evidence(second)
        _end(client, token, phone, call1, config)
        evidence["postgres_after_call_1"] = _db_evidence(
            make_conninfo(values["DATABASE_URL"], dbname=dbs[config]), phone)

        call2 = _open_call(client, token, phone, config)
        cross = _turn(client, token, phone, call2, config,
                      "Phòng nhà tôi rộng bao nhiêu mét vuông?", 1)
        evidence["cross_call_retrieval"] = _turn_evidence(cross)
        if config == "full":
            update = _turn(client, token, phone, call2, config,
                           "Tôi cập nhật: phòng rộng 30 mét vuông, ngân sách tầm 6 triệu.", 2)
            evidence["supersession"] = _turn_evidence(update)
        _end(client, token, phone, call2, config)

        if config == "full":
            call3 = _open_call(client, token, phone, config)
            latest = _turn(client, token, phone, call3, config,
                           "Diện tích phòng mới nhất tôi vừa cập nhật là bao nhiêu?", 1)
            evidence["after_supersession_retrieval"] = _turn_evidence(latest)
            _end(client, token, phone, call3, config)
        evidence["postgres_final"] = _db_evidence(
            make_conninfo(values["DATABASE_URL"], dbname=dbs[config]), phone)
        client.close()
        report["arms"][config] = evidence
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")

    baseline = report["arms"]["baseline_no_memory"]
    full = report["arms"]["full"]
    report["assertions"] = {
        "baseline_no_cross_call_memory": (
            baseline["postgres_final"]["fact_values"] == {}
            and all(not e["memory_events"] for e in (
                baseline["single_turn"], baseline["same_call_followup"],
                baseline["cross_call_retrieval"]))),
        "full_persists_25m2": full["postgres_after_call_1"]["fact_values"].get(
            "room_area_m2") == "25",
        "full_supersedes_to_30m2": (
            full["postgres_final"]["fact_values"].get("room_area_m2") == "30"
            and any(write.get("op") == "supersede"
                    and write.get("key") == "room_area_m2"
                    for event in full["supersession"].get("memory_events", [])
                    for write in (event.get("writes") or []))),
        "full_cross_call_answer_mentions_25": bool(re.search(
            r"\b25\b", full["cross_call_retrieval"].get("agent_text", ""))),
        "full_after_supersession_answer_mentions_30": bool(re.search(
            r"\b30\b", full["after_supersession_retrieval"].get("agent_text", ""))),
        "full_same_call_answer_mentions_25": bool(re.search(
            r"\b25\b", full["same_call_followup"].get("agent_text", ""))),
        "baseline_same_call_answer_mentions_25": bool(re.search(
            r"\b25\b", baseline["same_call_followup"].get("agent_text", ""))),
        "completed_single_turn_both_arms": all(
            report["arms"][arm]["single_turn"]["status"] == "completed"
            for arm in report["arms"]),
    }
    infrastructure_assertions = {"baseline_no_cross_call_memory", "full_persists_25m2",
                                 "full_supersedes_to_30m2",
                                 "completed_single_turn_both_arms"}
    infrastructure_ok = all(report["assertions"][key]
                            for key in infrastructure_assertions)
    behavior_ok = all(value for key, value in report["assertions"].items()
                      if key not in infrastructure_assertions)
    report["execution_status"] = "completed" if infrastructure_ok else "incomplete"
    report["status"] = ("completed" if infrastructure_ok and behavior_ok else
                        "completed_with_behavioral_failures" if infrastructure_ok else
                        "incomplete_infrastructure_assertion")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    public = {"status": report["status"], "run_id": run_id,
              "assertions": report["assertions"],
              "calls": {arm: {
                  "turn_count": data["postgres_final"]["turn_count"],
                  "fact_keys": sorted(data["postgres_final"]["fact_values"]),
                  "memory_session_count": data["postgres_final"]["memory_session_count"],
              } for arm, data in report["arms"].items()}}
    print(json.dumps(public, ensure_ascii=True))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    run(parser.parse_args().run_id)


if __name__ == "__main__":
    main()
