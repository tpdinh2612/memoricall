"""Verify Dev-only imported history and a real MCP Call Brief on the configured DB."""

from __future__ import annotations

import json
import os
from collections import Counter

import psycopg

from scripts.ingest_btc_history import _pairs
from scripts.ingest_history import DEV, MANIFEST, prepare
from src.agent.live_memory import LIVE_NAMESPACE
from src.agent.mcp_gateway import LiveMCPGateway


def verify(dsn: str) -> dict:
    data, bundle, summary = prepare(DEV)
    manifest = json.loads(MANIFEST.read_text(
        encoding="utf-8"))
    dev_ids = set(manifest["dev_conversation_ids"])
    test_ids = set(manifest["test_conversation_ids"])
    test_customers = set(manifest["test_customer_ids"])
    with psycopg.connect(dsn) as conn:
        profiles = {row[0] for row in conn.execute(
            "SELECT customer_id FROM memory.customers WHERE namespace_id=%s",
            (LIVE_NAMESPACE.namespace_id,))}
        episode_ids = {row[0] for row in conn.execute(
            "SELECT session_id FROM memory.episodes WHERE namespace_id=%s",
            (LIVE_NAMESPACE.namespace_id,))}
        seeded_times = {row[0]: (row[1], row[2]) for row in conn.execute(
            "SELECT session_id,started_at,ended_at FROM memory.sessions "
            "WHERE namespace_id=%s AND session_id = ANY(%s)",
            (LIVE_NAMESPACE.namespace_id,
             [session.session_id for session in bundle.sessions])).fetchall()}
        fixture = conn.execute(
            "SELECT model_id,count(*) FROM live_turns WHERE model_provider='btc_fixture' "
            "GROUP BY model_id").fetchall()
        imported = {row[0] for row in conn.execute(
            "SELECT customer_id FROM live_import_customers")}
        linked_calls = {row[0] for row in conn.execute(
            "SELECT import_customer_id FROM live_calls WHERE import_customer_id IS NOT NULL")}
    if profiles != set(manifest["dev_customer_ids"]):
        raise ValueError("Memory profiles do not equal the Dev customer set")
    if not {f"fixture:{item}" for item in dev_ids} <= episode_ids:
        raise ValueError("Dev episodic Memory is incomplete")
    if any(seeded_times.get(session.session_id) != (
            session.started_at, session.ended_at) for session in bundle.sessions):
        raise ValueError("Dev Memory session timestamps differ from chronological projection")
    if imported & test_customers or linked_calls & test_customers:
        raise ValueError("Test customer history exists in the Dev DB")
    if {item for item, _ in fixture} != dev_ids or {item for item, _ in fixture} & test_ids:
        raise ValueError("Fixture turns do not match the Dev split")
    expected_turns = Counter({d["id"]: len(_pairs(d)) for d in data["dialogues"]})
    if dict(fixture) != dict(expected_turns):
        raise ValueError("Fixture turn counts differ from projected Dev history")
    by_customer: dict[str, list[dict]] = {}
    for row in data["dialogues"]:
        by_customer.setdefault(row["customer_id"], []).append(row)
    selected = next((cid for cid, rows in sorted(by_customer.items())
                     if len(rows) >= 2 and data["count_by_phone"][rows[0]["customer_phone"]] == 1),
                    None)
    if selected is None:
        raise ValueError("No unique-phone Dev customer with prior history")
    phone = by_customer[selected][0]["customer_phone"]
    with LiveMCPGateway(dsn) as gateway:
        brief = gateway.call("memory", "memory_preview", {"phone": phone})
    if (brief.get("status") != "resolved" or brief.get("customer_id") != selected
            or not (brief.get("previous") or {}).get("summary")):
        raise ValueError("MCP Call Brief did not retrieve the selected Dev history")
    return {"status": "verified", "dev_profiles": len(profiles),
            "dev_episodes": len(episode_ids & {f"fixture:{item}" for item in dev_ids}),
            "dev_fixture_turns": sum(dict(fixture).values()),
            "test_fixture_turns": 0, "brief_customer_id": selected,
            "brief_last_contact": brief["previous"]["date"],
            "dev_sha256": summary["dev_sha256"]}


def main() -> None:
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL missing; point it at the isolated Dev DB")
    print(json.dumps(verify(dsn), ensure_ascii=False))


if __name__ == "__main__":
    main()
