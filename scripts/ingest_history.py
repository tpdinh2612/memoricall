"""Import only the locked Dev split through the existing BTC seed/live importer."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from collections import defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path

import psycopg

from scripts.ingest_btc_all import apply as apply_existing
from scripts.ingest_btc_all import prepare as prepare_existing
from scripts.ingest_btc_all import ZONE

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "data/splits/dev.json"
MANIFEST = ROOT / "data/splits/split_manifest.json"
PROJECTION_VERSION = b"dev-history-projection-v2-chronological"


def prepare(input_path: Path) -> tuple[dict, object, dict]:
    if input_path.resolve() != DEV.resolve():
        raise ValueError("Only locked data/splits/dev.json may be imported")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    content = input_path.read_bytes()
    if hashlib.sha256(content).hexdigest() != manifest["dev_sha256"]:
        raise ValueError("Dev split hash changed; rerun review before ingest")
    rows = json.loads(content)["dialogues"]
    ids = {row["id"] for row in rows}
    customers = {row["customer_id"] for row in rows}
    if ids != set(manifest["dev_conversation_ids"]) or customers != set(
            manifest["dev_customer_ids"]):
        raise ValueError("Dev split IDs differ from manifest")
    if customers & set(manifest["test_customer_ids"]):
        raise ValueError("Test customer appears in Dev split")
    data, bundle, _ = prepare_existing()
    raw_by_id = {row["id"]: row for row in data["dialogues"]}
    if any(raw_by_id.get(row["id"]) != row for row in rows):
        raise ValueError("Dev dialogue differs from source transcript")
    data["dialogues"] = sorted(rows, key=lambda d: (
        d["customer_id"], d["call_date"], d["session_num"], d["id"]))
    data["people"] = {k: v for k, v in data["people"].items() if k in customers}
    data["phones"] = {k: v for k, v in data["phones"].items() if k in customers}
    # Count shared phones across the full CRM, including Test, to fail closed.
    data["count_by_phone"] = Counter(data["phones"].values()) + Counter(
        x["phone"] for x in data["crm"]["customers"]
        if x["customer_id"] not in customers)
    # Several scenario trajectories reuse a customer and date. Keep a stable
    # order for those calls without changing the source's scenario-local number.
    same_day: dict[tuple[str, str], int] = defaultdict(int)
    dated_sessions = []
    for session in sorted((x for x in bundle.sessions
                           if x.customer_id in customers
                           and x.session_id.removeprefix("fixture:") in ids),
                          key=lambda x: (x.customer_id, x.call_date, x.session_id)):
        key = (session.customer_id, session.call_date.isoformat())
        started = datetime.combine(session.call_date, time(9, 0), ZONE) + timedelta(
            minutes=20 * same_day[key])
        same_day[key] += 1
        dated_sessions.append(session.model_copy(update={
            "started_at": started, "ended_at": started + timedelta(minutes=10)}))
    bundle = bundle.model_copy(update={
        "customers": [x for x in bundle.customers if x.customer_id in customers],
        "identities": [x for x in bundle.identities if x.customer_id in customers],
        "sessions": dated_sessions,
        "sha256": hashlib.sha256(content + PROJECTION_VERSION).hexdigest(),
    })
    return data, bundle, {"customers": len(customers), "dialogues": len(rows),
                          "episodes": len(bundle.sessions),
                          "profile_customers": len(bundle.customers),
                          "profile_facts": 0,
                          "dev_sha256": manifest["dev_sha256"]}


def check_contamination(dsn: str) -> None:
    """Refuse a database that already holds Test transcript or imported history."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    test_ids = manifest["test_conversation_ids"]
    test_customers = manifest["test_customer_ids"]
    with psycopg.connect(dsn) as conn:
        if conn.execute("SELECT to_regclass('public.live_turns')").fetchone()[0]:
            row = conn.execute(
                "SELECT model_id FROM live_turns WHERE model_provider='btc_fixture' "
                "AND model_id = ANY(%s) LIMIT 1", (test_ids,)).fetchone()
            if row:
                raise ValueError(f"Database contains Test transcript {row[0]}; use a new DB")
        if conn.execute("SELECT to_regclass('public.live_import_customers')").fetchone()[0]:
            row = conn.execute(
                "SELECT customer_id FROM live_import_customers "
                "WHERE customer_id = ANY(%s) LIMIT 1", (test_customers,)).fetchone()
            if row:
                raise ValueError(f"Database contains Test history {row[0]}; use a new DB")
        if conn.execute("SELECT to_regclass('public.live_calls')").fetchone()[0]:
            row = conn.execute(
                "SELECT import_customer_id FROM live_calls "
                "WHERE import_customer_id = ANY(%s) LIMIT 1", (test_customers,)).fetchone()
            if row:
                raise ValueError("Database contains Test imported calls; use a new DB")
        if conn.execute("SELECT to_regclass('public.live_customers')").fetchone()[0]:
            row = conn.execute(
                "SELECT customer_id FROM live_customers "
                "WHERE customer_id = ANY(%s) LIMIT 1", (test_customers,)).fetchone()
            if row:
                raise ValueError("Database contains Test customer identity; use a new DB")
        if conn.execute("SELECT to_regclass('memory.sessions')").fetchone()[0]:
            row = conn.execute(
                "SELECT session_id FROM memory.sessions "
                "WHERE session_id = ANY(%s) LIMIT 1",
                ([f"fixture:{item}" for item in test_ids],)).fetchone()
            if row:
                raise ValueError("Database contains Test episodic history; use a new DB")
        if conn.execute("SELECT to_regclass('memory.customers')").fetchone()[0]:
            row = conn.execute(
                "SELECT customer_id FROM memory.customers "
                "WHERE customer_id = ANY(%s) LIMIT 1", (test_customers,)).fetchone()
            if row:
                raise ValueError("Database contains Test Memory profile; use a new DB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEV)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    data, bundle, summary = prepare(args.input)
    if not args.apply:
        print(json.dumps({"status": "dry_run", **summary}, ensure_ascii=False))
        return
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL must be set in this terminal for an isolated Dev DB")
    check_contamination(dsn)
    result = apply_existing(dsn, data, bundle)
    print(json.dumps({"status": "applied", **summary, **result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
