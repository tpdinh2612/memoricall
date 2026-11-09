"""Load a small, provenance-labelled BTC fixture subset into the live tables."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from scripts.ingest_live_data import _chunks
from src.tools.live_backend import init_live_db

ROOT = Path(__file__).resolve().parents[1]
SKUS = ("SKU-AP-X", "SKU-AP-Y", "SKU-AP-MINI", "SKU-AP-PRO", "SKU-XM-4L", "SKU-XM-4P")
POLICIES = ("chinh-sach-doi-tra.md", "chinh-sach-bao-hanh.md",
            "chinh-sach-van-chuyen-thanh-toan.md", "faq.md")


def main() -> None:
    load_dotenv(ROOT / ".env")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL missing")
    products = json.loads((ROOT / "catalog/products.json").read_text(encoding="utf-8"))
    customers = json.loads((ROOT / "catalog/crm_seed.json").read_text(encoding="utf-8"))
    timeline = json.loads((ROOT / "catalog/inventory_timeline.json").read_text(encoding="utf-8"))
    reference_date = products["reference_date"]
    init_live_db(dsn)
    counts = {"products": 0, "customers": 0, "policy_chunks": 0}
    with psycopg.connect(dsn) as conn:
        for product in products["products"]:
            if product["sku"] not in SKUS:
                continue
            sku, stock, stock_date = product["sku"], product["stock"], reference_date
            events = sorted((e for e in timeline["events"] if e["sku"] == sku
                             and e["date"] >= stock_date), key=lambda e: e["date"])
            if events:
                stock, stock_date = events[-1]["qty"], events[-1]["date"]
            description = ", ".join(str(v) for v in product.get("attributes", {}).values())
            result = conn.execute("""
                INSERT INTO live_products(sku,name,description,price_vnd,stock_qty,source,
                                          price_as_of,stock_as_of)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT(sku) DO UPDATE SET name=excluded.name,description=excluded.description,
                price_vnd=excluded.price_vnd,stock_qty=excluded.stock_qty,source=excluded.source,
                price_as_of=excluded.price_as_of,stock_as_of=excluded.stock_as_of,
                updated_at=now() WHERE live_products.source LIKE 'btc_demo:%%'
            """, (sku, product["name"], description, product["list_price_vnd"], stock,
                  "btc_demo:catalog/products.json", reference_date, stock_date))
            counts["products"] += result.rowcount
        for customer in customers["customers"][:3]:
            result = conn.execute("""
                INSERT INTO live_customers(customer_id,phone,name,notes,source)
                VALUES(%s,%s,%s,%s,%s)
                ON CONFLICT(customer_id) DO UPDATE SET phone=excluded.phone,name=excluded.name,
                notes=excluded.notes,source=excluded.source,updated_at=now()
                WHERE live_customers.source LIKE 'btc_demo:%%'
            """, (customer["customer_id"], customer["phone"], customer["name"],
                  f"BTC fixture region={customer.get('region', '')}",
                  "btc_demo:catalog/crm_seed.json"))
            counts["customers"] += result.rowcount
        conn.execute("DELETE FROM live_policy_chunks WHERE source_path LIKE 'btc_demo:%%'")
        for filename in POLICIES:
            path = ROOT / "policy" / filename
            for index, chunk in enumerate(_chunks(path.read_text(encoding="utf-8"))):
                source = f"btc_demo:policy/{filename}"
                chunk_id = "btc-demo:" + hashlib.sha256(
                    f"{source}:{index}".encode()
                ).hexdigest()[:24]
                conn.execute("""
                    INSERT INTO live_policy_chunks(chunk_id,source_path,title,body,content_hash)
                    VALUES(%s,%s,%s,%s,%s)
                """, (chunk_id, source, path.stem, chunk,
                      hashlib.sha256(chunk.encode()).hexdigest()))
                counts["policy_chunks"] += 1
    print(json.dumps({"source": "BTC fixture snapshot", "price_reference_date": reference_date,
                      **counts}))


if __name__ == "__main__":
    main()
