"""PostgreSQL business tools. Empty tables mean unknown facts, never demo answers."""

from __future__ import annotations

import re
import os
from functools import lru_cache
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from src.agent.live_memory import LIVE_NAMESPACE
from src.memory.database import migrate
from src.memory.privacy import redact_text


@lru_cache(maxsize=4)
def init_live_db(dsn: str) -> None:
    """Apply ordered checksummed migrations once per API process and database."""
    migrate(dsn)


def _words(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[\wÀ-ỹ]+", text) if len(w) > 1][:20]


@lru_cache(maxsize=2)
def _knowledge_service(dsn: str):
    from src.rag.service import KnowledgeService

    return KnowledgeService(dsn=dsn)


class LiveTools:
    def __init__(self, dsn: str, phone: str, call_id: str,
                 call_date: date | None = None) -> None:
        self.dsn, self.phone, self.call_id = dsn, phone, str(UUID(call_id))
        self.call_date = call_date or date.today()

    def customer_id(self, conn: psycopg.Connection[Any]) -> str | None:
        owners = conn.execute("""
            SELECT count(DISTINCT import_customer_id) FROM live_calls
            WHERE phone=%s AND import_customer_id IS NOT NULL
        """, (self.phone,)).fetchone()[0]
        if owners > 1:
            return None
        row = conn.execute(
            "SELECT customer_id FROM live_customers WHERE phone=%s", (self.phone,)
        ).fetchone()
        if not row:
            return None
        if owners == 1:
            imported = conn.execute("""
                SELECT min(import_customer_id) FROM live_calls
                WHERE phone=%s AND import_customer_id IS NOT NULL
            """, (self.phone,)).fetchone()[0]
            if imported != row[0]:
                return None
        has_memory = conn.execute(
            "SELECT to_regclass('memory.customer_identities') IS NOT NULL"
        ).fetchone()[0]
        if has_memory:
            ids = conn.execute("""
                SELECT array_agg(DISTINCT customer_id) FROM memory.customer_identities
                WHERE namespace_id=%s AND kind='phone' AND value=%s
            """, (LIVE_NAMESPACE.namespace_id, self.phone)).fetchone()[0] or []
            if ids and ids != [row[0]]:
                return None
        return row[0]

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name not in {
            "catalog_search", "inventory_check", "crm_get_customer", "order_status",
            "policy_search", "order_create", "handoff_create",
        }:
            return {"error": "unknown_tool"}
        rag_backend = os.getenv("RAG_BACKEND", "verified")
        if name == "policy_search" and rag_backend not in {"verified", "live_lexical"}:
            return {"error": "invalid_rag_backend", "chunks": []}
        if name == "policy_search" and rag_backend == "verified":
            from src.contracts.knowledge import KnowledgeRequest

            query = redact_text(str(args.get("query", ""))).strip()[:4000]
            if not query:
                return {"error": "query_required"}
            try:
                request = KnowledgeRequest(
                    knowledge_schema_version="knowledge/1.0",
                    request_id="live-policy-query", query_redacted=query,
                    call_date=self.call_date, top_k=5,
                )
                result = _knowledge_service(self.dsn).search(request)
                if "OPERATIONAL_ERROR" in result.warnings:
                    return {"error": "rag_unavailable", "decision": result.decision,
                            "chunks": []}
                view = result.model_view()
                return {"decision": view["decision"], "reason": view["reason"],
                        "required_tools": view.get("required_tools", []),
                        "chunks": [{"id": e["chunk_id"], "source": e["source_path"],
                                    "text": e["text"]} for e in view["safe_evidence"]]
                        if view["decision"] in {"answerable", "needs_clarification"} else []}
            except Exception:
                return {"error": "rag_unavailable", "chunks": []}
        with psycopg.connect(self.dsn) as conn:
            if name == "crm_get_customer":
                return {"found": self.customer_id(conn) is not None}
            if name == "catalog_search":
                query = str(args.get("query", "")).strip()[:120]
                if not query:
                    return {"error": "query_required"}
                pattern = f"%{query}%"
                rows = conn.execute("""
                    SELECT sku,name,description,price_vnd,source,updated_at,price_as_of
                    FROM live_products WHERE active AND
                    (sku ILIKE %s OR name ILIKE %s OR description ILIKE %s)
                    ORDER BY name LIMIT 10
                """, (pattern, pattern, pattern)).fetchall()
                items = []
                for row in rows:
                    item = dict(zip(
                        ("sku", "name", "description", "price_vnd", "source", "updated_at", "price_as_of"),
                        (row[0], row[1], row[2], row[3], Path(row[4]).name,
                         row[5].isoformat(), row[6].isoformat() if row[6] else None),
                    ))
                    # The BTC demo importer stores room_area_m2 as the first
                    # description value. Label it for the model without
                    # changing or guessing attributes of other data sources.
                    if row[4].startswith("btc_demo:"):
                        area = re.match(r"^\s*(\d{1,3})\s*,", row[2])
                        if area:
                            item["room_area_m2"] = int(area.group(1))
                    items.append(item)
                return {"items": items}
            if name == "inventory_check":
                sku = str(args.get("sku", ""))
                row = conn.execute(
                    "SELECT stock_qty,stock_as_of FROM live_products WHERE sku=%s AND active", (sku,)
                ).fetchone()
                return {"found": bool(row), "sku": sku, "stock_qty": row[0],
                        "stock_as_of": row[1].isoformat() if row[1] else None,
                        "is_current": row[1] == self.call_date if row[1] else False,
                        "checked_at": self.call_date.isoformat()} if row else {"found": False}
            if name == "order_status":
                rows = conn.execute("""
                    SELECT order_id::text,sku,quantity,unit_price_vnd,status,created_at
                    FROM live_orders WHERE customer_id=%s ORDER BY created_at DESC LIMIT 10
                """, (self.customer_id(conn),)).fetchall()
                return {"orders": [dict(zip(
                    ("order_id", "sku", "quantity", "unit_price_vnd", "status", "created_at"),
                    (r[0], r[1], r[2], r[3], r[4], r[5].isoformat()),
                )) for r in rows]}
            if name == "policy_search":
                words = _words(str(args.get("query", "")))
                if not words:
                    return {"chunks": []}
                rows = conn.execute("""
                    SELECT chunk_id,source_path,title,body FROM live_policy_chunks
                    WHERE body ILIKE ANY(%s) OR title ILIKE ANY(%s) LIMIT 100
                """, ([f"%{w}%" for w in words], [f"%{w}%" for w in words])).fetchall()
                ranked = sorted(rows, key=lambda r: sum(
                    (r[2] + " " + r[3]).lower().count(w) for w in words
                ), reverse=True)[:5]
                return {"chunks": [{"id": r[0], "source": r[1], "title": r[2],
                                    "text": r[3][:1600]} for r in ranked]}
            if name == "order_create":
                sku = str(args.get("sku", ""))
                address = str(args.get("delivery_address", "")).strip()
                qty = args.get("quantity")
                key = str(args.get("idempotency_key", ""))
                if args.get("customer_confirmed") is not True or not address or not isinstance(qty, int) or not 1 <= qty <= 20:
                    return {"error": "explicit_confirmation_address_and_quantity_required"}
                if not re.fullmatch(
                    r"[0-9a-fA-F-]{36}:(?:[1-9][0-9]*|[0-9a-fA-F-]{36})", key
                ):
                    return {"error": "idempotency_key_required"}
                if not key.startswith(self.call_id + ":"):
                    return {"error": "idempotency_key_call_mismatch"}
                customer_id = self.customer_id(conn)
                if not customer_id:
                    return {"error": "customer_not_found"}
                # Serialize retries of the same turn before checking stock.
                conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
                prior = conn.execute("""
                    SELECT order_id::text,customer_id,sku,quantity,unit_price_vnd,delivery_address
                    FROM live_orders WHERE idempotency_key=%s
                """, (key,)).fetchone()
                if prior:
                    if (prior[1], prior[2], prior[3], prior[5]) != (customer_id, sku, qty, address):
                        return {"error": "idempotency_key_conflict"}
                    return {"order_id": prior[0], "status": "created", "sku": sku,
                            "quantity": qty, "unit_price_vnd": prior[4], "replayed": True}
                row = conn.execute(
                    "SELECT price_vnd,stock_qty,price_as_of,stock_as_of FROM live_products WHERE sku=%s AND active FOR UPDATE",
                    (sku,),
                ).fetchone()
                if not row or row[0] is None or row[1] is None or row[1] < qty:
                    return {"error": "price_or_stock_unavailable"}
                if row[2] != self.call_date or row[3] != self.call_date:
                    return {"error": "price_or_stock_snapshot_stale"}
                order_id = str(uuid4())
                conn.execute("""
                    INSERT INTO live_orders(order_id,customer_id,call_id,sku,quantity,unit_price_vnd,delivery_address,idempotency_key)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                """, (order_id, customer_id, self.call_id, sku, qty, row[0], address, key))
                conn.execute("UPDATE live_products SET stock_qty=stock_qty-%s,updated_at=now() WHERE sku=%s", (qty, sku))
                return {"order_id": order_id, "status": "created", "sku": sku,
                        "quantity": qty, "unit_price_vnd": row[0]}
            reason = str(args.get("reason", "")).strip()[:500]
            if not reason:
                return {"error": "reason_required"}
            existing = conn.execute("""
                SELECT handoff_id::text,status FROM live_handoffs
                WHERE call_id=%s AND status IN ('pending','accepted')
                ORDER BY created_at DESC LIMIT 1
            """, (self.call_id,)).fetchone()
            if existing:
                return {"handoff_id": existing[0], "status": existing[1]}
            handoff_id = str(uuid4())
            conn.execute(
                "INSERT INTO live_handoffs(handoff_id,call_id,reason) VALUES(%s,%s,%s)",
                (handoff_id, self.call_id, reason),
            )
            return {"handoff_id": handoff_id, "status": "pending"}
