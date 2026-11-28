"""Idempotently import the full BTC demo catalog and projected conversation history.

Dry run by default. Historical prices, promotions and stock are snapshots, not live offers.
Evaluation labels, metadata and expected answers are never copied into agent memory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv

from scripts.ingest_btc_history import _pairs
from src.agent.live_memory import LIVE_NAMESPACE
from src.memory.database import SeedStore, migrate
from src.memory.models import Customer, IdentityMapping, SeedSource, Session
from src.memory.seed_adapter import SeedBundle

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog"
HISTORY = ROOT / "data/telesale_cases_full.json"
ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def _source(path: Path, record: str) -> SeedSource:
    return SeedSource(file=path.name, record_ref=record,
                      sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def prepare() -> tuple[dict, SeedBundle, dict]:
    products = json.loads((CATALOG / "products.json").read_text(encoding="utf-8"))
    crm = json.loads((CATALOG / "crm_seed.json").read_text(encoding="utf-8"))
    transcript = json.loads(HISTORY.read_text(encoding="utf-8"))
    dialogues = transcript["dialogues"]
    ids = [d["id"] for d in dialogues]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate dialogue ID")
    crm_by_id = {c["customer_id"]: c for c in crm["customers"]}
    if len(crm_by_id) != len(crm["customers"]):
        raise ValueError("duplicate CRM ID")
    people = dict(crm_by_id)
    phones: dict[str, str] = {}
    for d in dialogues:
        cid, phone = d["customer_id"], d["customer_phone"]
        if cid in phones and phones[cid] != phone:
            raise ValueError("one customer has conflicting phones")
        if cid in crm_by_id and crm_by_id[cid]["phone"] != phone:
            raise ValueError("transcript phone disagrees with CRM")
        if date.fromisoformat(d["call_date"]) > date.today():
            raise ValueError("future fixture dialogue")
        phones[cid] = phone
        people.setdefault(cid, {"customer_id": cid, "phone": phone,
                                 "name": d.get("customer_name"),
                                 "region": d.get("customer_region")})
    for cid, c in crm_by_id.items():
        phones.setdefault(cid, c["phone"])
    count_by_phone = Counter(phones.values())
    customer_records, identities, sessions = [], [], []
    for cid, person in sorted(people.items()):
        path = CATALOG / "crm_seed.json" if cid in crm_by_id else HISTORY
        source = _source(path, f"customers/{cid}")
        customer_records.append(Customer(customer_id=cid, name=person.get("name"),
                                         honorific=person.get("honorific"),
                                         region=person.get("region"), source=source))
        for kind in ("phone", "zalo_id", "fb_id"):
            value = person.get(kind)
            if value:
                identities.append(IdentityMapping(
                    identity_id=str(uuid5(NAMESPACE_URL, f"btc:{cid}:{kind}:{value}")),
                    customer_id=cid, kind=kind, value=value, source=source))
    for d in dialogues:
        pairs = _pairs(d)
        # Summary is sourced exclusively from projected dialogue turns.
        summary = " | ".join(f"Khách: {c} / Agent: {a}" for c, a in pairs[-3:])[:1600]
        if not summary:
            summary = "Phiên không có lời thoại khách hàng đã xác minh."
        channel = {"hotline": "hotline", "zalo_call": "zalo_oa",
                   "zalo_chat": "zalo_oa", "facebook_chat": "chat_fanpage"}[d["channel"]]
        sessions.append(Session(session_id=f"fixture:{d['id']}",
                                customer_id=d["customer_id"],
                                channel=channel, call_date=date.fromisoformat(d["call_date"]),
                                status="closed", summary=summary, outcome="khac",
                                source=_source(HISTORY, f"dialogues/{d['id']}")))
    digest = hashlib.sha256((HISTORY.read_bytes() + (CATALOG / "crm_seed.json").read_bytes())).hexdigest()
    bundle = SeedBundle(customers=customer_records, identities=identities,
                        sessions=sessions, sha256=digest)
    sku_count = len(products["products"]) + sum(len(p["variants"]) for p in products["products"])
    summary = {"catalog_files": len([p for p in CATALOG.iterdir() if p.is_file()]),
               "products_and_variants": sku_count, "customers": len(people),
               "shared_phones": sum(n > 1 for n in count_by_phone.values()),
               "dialogues": len(dialogues), "turns": sum(len(_pairs(d)) for d in dialogues),
               "policy": "handled by scripts.rag_cli ingest --dense"}
    return {"products": products, "crm": crm, "dialogues": dialogues,
            "people": people, "phones": phones, "count_by_phone": count_by_phone}, bundle, summary


def apply(dsn: str, data: dict, bundle: SeedBundle) -> dict:
    migrate(dsn)
    seed = SeedStore(dsn).import_seed(LIVE_NAMESPACE, bundle)
    products = data["products"]
    reference = date.fromisoformat(products["reference_date"])
    timeline = json.loads((CATALOG / "inventory_timeline.json").read_text(encoding="utf-8"))
    latest = {}
    for event in timeline["events"]:
        when = date.fromisoformat(event["date"])
        if when <= date.today() and (event["sku"] not in latest or when > latest[event["sku"]][0]):
            latest[event["sku"]] = (when, event["qty"])
    counts = {"catalog_sources_added": 0, "products_added": 0,
              "customers_added": 0, "calls_added": 0, "turns_added": 0,
              "memory_seed": seed["status"]}
    session_starts = {s.session_id: s.started_at for s in bundle.sessions
                      if s.started_at is not None}
    with psycopg.connect(dsn) as conn:
        for path in sorted(p for p in CATALOG.iterdir() if p.is_file()):
            relative = path.relative_to(ROOT).as_posix()
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            row = conn.execute("SELECT sha256 FROM live_catalog_sources WHERE source_path=%s",
                               (relative,)).fetchone()
            if row and row[0] != digest:
                raise ValueError(f"catalog source changed: {relative}; review before reimport")
            counts["catalog_sources_added"] += conn.execute("""
                INSERT INTO live_catalog_sources(source_path,sha256,content)
                VALUES(%s,%s,%s) ON CONFLICT DO NOTHING
            """, (relative, digest, content)).rowcount
        for product in products["products"]:
            entries = [(product["sku"], product["name"], product["list_price_vnd"],
                        product["stock"], product["attributes"])]
            for variant in product["variants"]:
                attrs = {**product["attributes"], "size": variant.get("size"),
                         "color": variant.get("color")}
                entries.append((variant["variant_sku"], product["name"],
                                product["list_price_vnd"] + variant["price_delta_vnd"],
                                variant["stock"], attrs))
            for sku, name, price, stock, attrs in entries:
                # Keep area in the established live catalog description format.
                description = f"{attrs.get('room_area_m2', '')}, {json.dumps(attrs, ensure_ascii=False)}"
                stock_date, qty = latest.get(sku, (reference, stock))
                old = conn.execute("SELECT source FROM live_products WHERE sku=%s", (sku,)).fetchone()
                if old and not old[0].startswith("btc_demo:"):
                    raise ValueError(f"operator product already uses {sku}")
                counts["products_added"] += conn.execute("""
                    INSERT INTO live_products(sku,name,description,price_vnd,stock_qty,
                                              source,price_as_of,stock_as_of)
                    VALUES(%s,%s,%s,%s,%s,'btc_demo:catalog/products.json',%s,%s)
                    ON CONFLICT DO NOTHING
                """, (sku, name, description, price, qty, reference, stock_date)).rowcount
        for cid, person in sorted(data["people"].items()):
            phone = data["phones"][cid]
            source_path = "catalog/crm_seed.json" if cid in {
                x["customer_id"] for x in data["crm"]["customers"]} else "data/telesale_cases_full.json"
            source = ROOT / source_path
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            old = conn.execute("SELECT phone FROM live_import_customers WHERE customer_id=%s",
                               (cid,)).fetchone()
            if old and old[0] != phone:
                raise ValueError("import customer phone changed")
            conn.execute("""INSERT INTO live_import_customers
                (customer_id,phone,source_path,source_sha256) VALUES(%s,%s,%s,%s)
                ON CONFLICT DO NOTHING""", (cid, phone, source_path, digest))
            if data["count_by_phone"][phone] > 1:
                continue
            current = conn.execute("SELECT customer_id,phone FROM live_customers WHERE phone=%s OR customer_id=%s",
                                   (phone, cid)).fetchone()
            if current and current != (cid, phone):
                raise ValueError("live customer identity conflict")
            counts["customers_added"] += conn.execute("""
                INSERT INTO live_customers(customer_id,phone,name,notes,source)
                VALUES(%s,%s,%s,'BTC demo customer',%s) ON CONFLICT DO NOTHING
            """, (cid, phone, person.get("name"), "btc_demo:" + source_path)).rowcount
        for d in data["dialogues"]:
            cid, phone = d["customer_id"], d["customer_phone"]
            call_id = str(uuid5(NAMESPACE_URL, "btc-demo-history:" + d["id"]))
            started = session_starts.get(f"fixture:{d['id']}") or datetime.combine(
                date.fromisoformat(d["call_date"]), time(9, 0), ZONE)
            linked = conn.execute("SELECT customer_id FROM live_customers WHERE phone=%s",
                                  (phone,)).fetchone()
            live_cid = cid if linked and linked[0] == cid else None
            counts["calls_added"] += conn.execute("""
                INSERT INTO live_calls(call_id,customer_id,phone,channel,started_at,ended_at,import_customer_id)
                VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """, (call_id, live_cid, phone, "btc_fixture:" + d["channel"],
                  started, started + timedelta(minutes=10), cid)).rowcount
            owner = conn.execute("SELECT phone,import_customer_id,channel FROM live_calls WHERE call_id=%s",
                                 (call_id,)).fetchone()
            if owner[0] != phone or owner[2] != "btc_fixture:" + d["channel"] or owner[1] not in (None, cid):
                raise ValueError("historical call identity conflict")
            if owner[1] is None:
                conn.execute("UPDATE live_calls SET import_customer_id=%s WHERE call_id=%s",
                             (cid, call_id))
            for index, (customer_text, agent_text) in enumerate(_pairs(d), 1):
                old = conn.execute("SELECT model_provider,model_id FROM live_turns WHERE call_id=%s AND turn_no=%s",
                                   (call_id, index)).fetchone()
                if old and old != ("btc_fixture", d["id"]):
                    raise ValueError("historical turn identity conflict")
                trace = json.dumps([{"source": "data/telesale_cases_full.json",
                                     "dialogue_id": d["id"], "sha256": _source(HISTORY, "history").sha256}])
                counts["turns_added"] += conn.execute("""
                    INSERT INTO live_turns(call_id,turn_no,input_mode,customer_text,agent_text,
                                           tool_trace,model_provider,model_id,created_at)
                    VALUES(%s,%s,'fixture_text',%s,%s,%s,'btc_fixture',%s,%s)
                    ON CONFLICT DO NOTHING
                """, (call_id, index, customer_text, agent_text, trace, d["id"],
                      started + timedelta(seconds=index))).rowcount
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    data, bundle, summary = prepare()
    if not args.apply:
        print(json.dumps({"status": "dry_run", **summary}, ensure_ascii=False))
        return
    load_dotenv(ROOT / ".env")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL missing")
    print(json.dumps({"status": "imported", **summary, **apply(dsn, data, bundle)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
