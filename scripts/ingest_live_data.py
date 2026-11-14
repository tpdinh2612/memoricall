"""Import operator supplied business CSV and policy documents; no fixture defaults."""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
from datetime import date
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from src.tools.live_backend import init_live_db

ROOT = Path(__file__).resolve().parents[1]


def _rows(path: Path, required: set[str]):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path}: required columns {sorted(required)}")
        yield from reader


def _chunks(text: str, size: int = 1100) -> list[str]:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks, current = [], ""
    for paragraph in paragraphs:
        if len(current) + len(paragraph) > size and current:
            chunks.append(current)
            current = ""
        if len(paragraph) > size:
            chunks.extend(paragraph[i:i + size] for i in range(0, len(paragraph), size))
        else:
            current = (current + "\n\n" + paragraph).strip()
    if current:
        chunks.append(current)
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--products", type=Path, help="CSV: sku,name,description,price_vnd,stock_qty")
    parser.add_argument("--customers", type=Path, help="CSV: customer_id,phone,name,notes")
    parser.add_argument("--policy-dir", type=Path, help="Directory of approved current .md/.txt policies")
    args = parser.parse_args()
    if not any((args.products, args.customers, args.policy_dir)):
        parser.error("Supply at least one real data source")
    if args.policy_dir and args.policy_dir.resolve() == (ROOT / "policy").resolve():
        parser.error("BTC policy/ contains restricted and dated sections; use scripts.rag_cli ingest")
    load_dotenv(ROOT / ".env")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        parser.error("DATABASE_URL missing")
    init_live_db(dsn)
    counts = {"products": 0, "customers": 0, "policy_chunks": 0}
    with psycopg.connect(dsn) as conn:
        if args.products:
            for row in _rows(args.products, {"sku", "name", "description", "price_vnd", "stock_qty"}):
                conn.execute("""
                    INSERT INTO live_products(sku,name,description,price_vnd,stock_qty,source,price_as_of,stock_as_of)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(sku) DO UPDATE SET name=excluded.name,description=excluded.description,
                    price_vnd=excluded.price_vnd,stock_qty=excluded.stock_qty,source=excluded.source,
                    price_as_of=excluded.price_as_of,stock_as_of=excluded.stock_as_of,
                    updated_at=now()
                """, (row["sku"], row["name"], row["description"],
                      int(row["price_vnd"]) if row["price_vnd"] else None,
                      int(row["stock_qty"]) if row["stock_qty"] else None,
                      str(args.products.resolve()),
                      date.fromisoformat(row["as_of"]) if row.get("as_of") else date.today(),
                      date.fromisoformat(row["as_of"]) if row.get("as_of") else date.today()))
                counts["products"] += 1
        if args.customers:
            for row in _rows(args.customers, {"customer_id", "phone", "name", "notes"}):
                conn.execute("""
                    INSERT INTO live_customers(customer_id,phone,name,notes,source)
                    VALUES(%s,%s,%s,%s,%s)
                    ON CONFLICT(customer_id) DO UPDATE SET phone=excluded.phone,name=excluded.name,
                    notes=excluded.notes,source=excluded.source,updated_at=now()
                """, (row["customer_id"], row["phone"], row["name"], row["notes"],
                      str(args.customers.resolve())))
                counts["customers"] += 1
        if args.policy_dir:
            base = args.policy_dir.resolve()
            conn.execute("DELETE FROM live_policy_chunks")
            for path in sorted(p for p in base.rglob("*") if p.suffix.lower() in {".md", ".txt"}):
                if any(tag in path.name.upper() for tag in ("HET-HIEU-LUC", "NOI-BO")):
                    continue
                relative = path.relative_to(base).as_posix()
                content = path.read_text(encoding="utf-8-sig")
                chunks = _chunks(content)
                for index, chunk in enumerate(chunks):
                    chunk_id = hashlib.sha256(f"{relative}:{index}".encode()).hexdigest()[:24]
                    digest = hashlib.sha256(chunk.encode()).hexdigest()
                    conn.execute("""
                        INSERT INTO live_policy_chunks(chunk_id,source_path,title,body,content_hash)
                        VALUES(%s,%s,%s,%s,%s)
                        ON CONFLICT(chunk_id) DO UPDATE SET body=excluded.body,
                        content_hash=excluded.content_hash,indexed_at=now()
                    """, (chunk_id, relative, path.stem, chunk, digest))
                    counts["policy_chunks"] += 1
    print(counts)


if __name__ == "__main__":
    main()
