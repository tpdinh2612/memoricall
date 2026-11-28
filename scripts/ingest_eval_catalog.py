"""Import the same catalog snapshot into an isolated evaluation database."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import date
from pathlib import Path

import psycopg

from src.tools.live_backend import init_live_db

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog"


def prepare() -> tuple[list[tuple], dict]:
    products_path = CATALOG / "products.json"
    products = json.loads(products_path.read_text(encoding="utf-8"))
    reference = date.fromisoformat(products["reference_date"])
    timeline = json.loads((CATALOG / "inventory_timeline.json").read_text(encoding="utf-8"))
    latest = {}
    for event in timeline["events"]:
        when = date.fromisoformat(event["date"])
        if when <= date.today() and (event["sku"] not in latest or when > latest[
                event["sku"]][0]):
            latest[event["sku"]] = (when, event["qty"])
    rows = []
    for product in products["products"]:
        entries = [(product["sku"], product["name"], product["list_price_vnd"],
                    product["stock"], product["attributes"])]
        entries.extend((v["variant_sku"], product["name"],
                        product["list_price_vnd"] + v["price_delta_vnd"], v["stock"],
                        {**product["attributes"], "size": v.get("size"),
                         "color": v.get("color")}) for v in product["variants"])
        for sku, name, price, stock, attrs in entries:
            stock_date, qty = latest.get(sku, (reference, stock))
            rows.append((sku, name,
                         f"{attrs.get('room_area_m2', '')}, "
                         + json.dumps(attrs, ensure_ascii=False),
                         price, qty, reference, stock_date))
    return rows, {p.relative_to(ROOT).as_posix():
                  hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in CATALOG.iterdir() if p.is_file()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    rows, source_hashes = prepare()
    if not args.apply:
        print(json.dumps({"status": "dry_run", "sku_count": len(rows),
                          "sources": source_hashes}, ensure_ascii=False))
        return
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL missing")
    init_live_db(dsn)
    added = 0
    with psycopg.connect(dsn) as conn:
        for source_path, digest in source_hashes.items():
            old = conn.execute(
                "SELECT sha256 FROM live_catalog_sources WHERE source_path=%s",
                (source_path,)).fetchone()
            if old and old[0] != digest:
                raise ValueError("Catalog source changed; review snapshot")
            conn.execute(
                "INSERT INTO live_catalog_sources(source_path,sha256,content) "
                "VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                (source_path, digest, (ROOT / source_path).read_bytes()))
        for row in rows:
            old = conn.execute("SELECT source,price_vnd,stock_qty FROM live_products "
                               "WHERE sku=%s", (row[0],)).fetchone()
            if old and old != ("btc_demo:catalog/products.json", row[3], row[4]):
                raise ValueError(f"Catalog SKU {row[0]} differs from locked snapshot")
            added += conn.execute(
                "INSERT INTO live_products(sku,name,description,price_vnd,stock_qty,"
                "source,price_as_of,stock_as_of) "
                "VALUES(%s,%s,%s,%s,%s,'btc_demo:catalog/products.json',%s,%s) "
                "ON CONFLICT DO NOTHING", row).rowcount
    print(json.dumps({"status": "applied", "sku_count": len(rows),
                      "products_added": added}, ensure_ascii=False))


if __name__ == "__main__":
    main()
