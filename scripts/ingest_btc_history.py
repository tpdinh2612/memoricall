"""Import one explicitly selected BTC demo customer's past dialogue text.

This is for a live UI demonstration. It must not be used as evaluation input.
Gold entities, scenario labels, notes and full_text never enter live tables.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv

from src.agent.live_system import _safe_external_text
from src.tools.live_backend import init_live_db

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/telesale_cases_full.json"
ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def _project_text(turn: dict) -> str:
    """Keep only dialogue wording, dropping known identity/address spans."""
    if "phone" in turn.get("entities", {}):
        return "[khách cung cấp số điện thoại; nội dung riêng đã ẩn]"
    text = _safe_external_text(turn["text"])
    text = re.sub(r"(?i)\b(lấy về|giao đến|ship về)\s+\d+[^?.\n]{0,110}",
                  "[địa chỉ giao hàng đã ẩn]", text)
    return text[:600]


def _pairs(dialogue: dict) -> list[tuple[str, str]]:
    """Pair each customer utterance with its next agent reply, preserving order."""
    pairs: list[tuple[str, str]] = []
    pending: str | None = None
    for turn in dialogue["turns"]:
        if turn["speaker"] == "C":
            if pending is not None:
                pairs.append((pending, ""))
            pending = _project_text(turn)
        elif turn["speaker"] == "A" and pending is not None:
            pairs.append((pending, _project_text(turn)))
            pending = None
    if pending is not None:
        pairs.append((pending, ""))
    return pairs


def prepare(customer_id: str) -> tuple[dict, list[dict], str]:
    crm = json.loads((ROOT / "catalog/crm_seed.json").read_text(encoding="utf-8"))
    customers = [c for c in crm["customers"] if c["customer_id"] == customer_id]
    if len(customers) != 1:
        raise ValueError("customer_id is not unique in CRM seed")
    customer = customers[0]
    raw = SOURCE.read_bytes()
    data = json.loads(raw)
    dialogues = [d for d in data["dialogues"] if d["customer_id"] == customer_id]
    if not dialogues or any(d["customer_phone"] != customer["phone"] for d in dialogues):
        raise ValueError("dialogue phone does not match CRM seed")
    ids = [d["id"] for d in dialogues]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate dialogue id")
    for dialogue in dialogues:
        if date.fromisoformat(dialogue["call_date"]) > date.today():
            raise ValueError("future dialogue cannot be imported")
    return customer, sorted(dialogues, key=lambda d: (d["call_date"], d["session_num"], d["id"])), hashlib.sha256(raw).hexdigest()


def import_customer(dsn: str, customer: dict, dialogues: list[dict], source_hash: str) -> dict:
    phone, customer_id = customer["phone"], customer["customer_id"]
    init_live_db(dsn)
    count = {"customer_id": customer_id, "dialogues": 0, "turns": 0,
             "source_sha256": source_hash}
    with psycopg.connect(dsn) as conn:
        existing = conn.execute("SELECT customer_id FROM live_customers WHERE phone=%s", (phone,)).fetchone()
        if existing and existing[0] != customer_id:
            raise ValueError("phone belongs to a different CRM customer")
        conn.execute("""
            INSERT INTO live_customers(customer_id,phone,name,notes,source)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT(customer_id) DO NOTHING
        """, (customer_id, phone, customer.get("name"), "BTC demo customer",
              "btc_demo:catalog/crm_seed.json"))
        linked = conn.execute("SELECT customer_id FROM live_customers WHERE phone=%s", (phone,)).fetchone()
        if not linked or linked[0] != customer_id:
            raise ValueError("CRM customer identity conflict")
        for dialogue in dialogues:
            call_id = str(uuid5(NAMESPACE_URL, "btc-demo-history:" + dialogue["id"]))
            started = datetime.combine(date.fromisoformat(dialogue["call_date"]),
                                       time(9, 0), ZONE)
            conn.execute("""
                INSERT INTO live_calls(call_id,customer_id,phone,channel,started_at,ended_at)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(call_id) DO NOTHING
            """, (call_id, customer_id, phone, "btc_fixture:" + dialogue["channel"],
                  started, started + timedelta(minutes=10)))
            owner = conn.execute("SELECT customer_id,phone FROM live_calls WHERE call_id=%s",
                                 (call_id,)).fetchone()
            if owner != (customer_id, phone):
                raise ValueError("historical call identity conflict")
            count["dialogues"] += 1
            for index, (customer_text, agent_text) in enumerate(_pairs(dialogue), 1):
                old = conn.execute("""
                    SELECT model_provider,model_id,tool_trace FROM live_turns
                    WHERE call_id=%s AND turn_no=%s
                """, (call_id, index)).fetchone()
                if old and (old[0] != "btc_fixture" or old[1] != dialogue["id"]
                            or not isinstance(old[2], list) or not old[2]
                            or not isinstance(old[2][0], dict)
                            or old[2][0].get("sha256") != source_hash):
                    raise ValueError("historical turn source changed; review before reimport")
                inserted = conn.execute("""
                    INSERT INTO live_turns(call_id,turn_no,input_mode,customer_text,agent_text,
                                           tool_trace,model_provider,model_id,created_at)
                    VALUES(%s,%s,'fixture_text',%s,%s,%s,'btc_fixture',%s,%s)
                    ON CONFLICT(call_id,turn_no) DO NOTHING
                """, (call_id, index, customer_text, agent_text,
                      json.dumps([{"source": "data/telesale_cases_full.json",
                                   "dialogue_id": dialogue["id"], "sha256": source_hash}]),
                      dialogue["id"], started + timedelta(seconds=index)))
                count["turns"] += inserted.rowcount
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer-id", required=True, help="One CRM seed ID, e.g. C004")
    parser.add_argument("--apply", action="store_true", help="Write selected history to live DB")
    args = parser.parse_args()
    customer, dialogues, digest = prepare(args.customer_id)
    summary = {"customer_id": args.customer_id, "dialogues": len(dialogues),
               "turns": sum(len(_pairs(d)) for d in dialogues), "source_sha256": digest}
    if not args.apply:
        print(json.dumps({"status": "dry_run", **summary}))
        return
    load_dotenv(ROOT / ".env")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL missing")
    print(json.dumps({"status": "imported", **import_customer(dsn, customer, dialogues, digest)}))


if __name__ == "__main__":
    main()
