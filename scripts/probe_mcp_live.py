"""Exercise real MCP stdio read/write in a database created and owned by this probe."""

from __future__ import annotations

import json
import os
from uuid import uuid4
from unittest.mock import patch

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.ingest_btc_all import apply, prepare
from src.agent.live_memory import LIVE_NAMESPACE
from src.agent.live_system import LiveSystemAgent, ModelConfig, NativeToolModel
from src.agent.mcp_gateway import (MCPCatalogAdapter, MCPCallError,
                                   MCPMemoryAdapter, LiveMCPGateway)
from src.memory.database import SeedStore, migrate


def main() -> None:
    load_dotenv()
    admin_dsn = os.environ["TEST_DATABASE_URL"]
    dbname = "btc_mcp_probe_" + uuid4().hex
    with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=5) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        try:
            dsn = make_conninfo(admin_dsn, dbname=dbname)
            migrate(dsn)
            data, bundle, _ = prepare()
            SeedStore(dsn).import_seed(LIVE_NAMESPACE, bundle)
            apply(dsn, data, bundle)
            phone, customer_id = "0952059972", "C004"
            call_id = str(uuid4())
            with psycopg.connect(dsn) as conn:
                conn.execute("""
                    INSERT INTO live_calls(call_id,customer_id,phone,channel)
                    VALUES(%s,%s,%s,'chat')
                """, (call_id, customer_id, phone))
                sku = conn.execute("SELECT sku FROM live_products WHERE active ORDER BY sku LIMIT 1").fetchone()[0]
            with LiveMCPGateway(dsn) as gateway:
                preview = gateway.call("memory", "memory_preview", {"phone": phone})
                assert preview["customer_id"] == customer_id
                memory = MCPMemoryAdapter(gateway, call_id, phone, customer_id)
                working, episodes = memory.read()
                assert working["customer_id"] == customer_id and episodes
                updated = memory.observe(1, "Phòng 25 m2", "catalog", "text",
                                         {"room_area_m2": "25"})
                assert updated["revision"] > working["revision"]
                assert memory.read_context()["profile_facts"]["room_area_m2"] == "25"
                try:
                    MCPMemoryAdapter(gateway, call_id, phone, "C999").read()
                except MCPCallError as exc:
                    assert "identity_mismatch" in str(exc)
                else:
                    raise AssertionError("wrong customer was allowed to read Memory")
                catalog = MCPCatalogAdapter(gateway, call_id, phone, customer_id)
                assert catalog.execute("crm_get_customer", {})["found"] is True
                assert catalog.execute("catalog_search", {"query": sku})["items"]
                assert catalog.execute("inventory_check", {"sku": sku})["found"] is True

                def classify(_model, context):
                    return {"normalized_query": context["query"],
                            "rewritten_query": context["query"],
                            "intent": "greeting", "path": "fast", "entities": {}}

                with patch.object(NativeToolModel, "process_query", classify), patch.object(
                    NativeToolModel, "run", side_effect=AssertionError("greeting should be fast")
                ):
                    full = LiveSystemAgent(dsn, ModelConfig("gemini", "gemini-2.5-flash", "fake"),
                                           phone, mcp_gateway=gateway)
                    full_result = full.run_turn("Xin chào")
                    catalog_result = LiveSystemAgent(
                        dsn, ModelConfig("gemini", "gemini-2.5-flash", "fake"), phone,
                        call_id=full_result["call_id"], mcp_gateway=gateway,
                    ).run_turn(f"Giá và tồn kho {sku}?")
                    baseline = LiveSystemAgent(dsn, ModelConfig("gemini", "gemini-2.5-flash", "fake"),
                                               phone, config="baseline_no_memory",
                                               mcp_gateway=gateway)
                    baseline_result = baseline.run_turn("Xin chào")
                full_mcp = [entry["name"] for entry in full_result["tool_calls"]
                            if entry.get("transport") == "mcp"]
                baseline_mcp = [entry["name"] for entry in baseline_result["tool_calls"]
                                if entry.get("transport") == "mcp"]
                assert full_mcp == ["memory_call_brief", "memory_observe_turn"]
                assert baseline_mcp == []
                catalog_mcp = [entry["name"] for entry in catalog_result["tool_calls"]
                               if entry.get("transport") == "mcp"]
                assert "catalog_search" in catalog_mcp
                assert "inventory_check" in catalog_mcp
                with psycopg.connect(dsn) as conn:
                    persisted = conn.execute("""
                        SELECT tool_trace FROM live_turns WHERE call_id=%s AND turn_no=1
                    """, (full_result["call_id"],)).fetchone()[0]
                    persisted_catalog = conn.execute("""
                        SELECT tool_trace FROM live_turns WHERE call_id=%s AND turn_no=2
                    """, (full_result["call_id"],)).fetchone()[0]
                assert [item["name"] for item in persisted if item.get("transport") == "mcp"] == full_mcp
                assert [item["name"] for item in persisted_catalog
                        if item.get("transport") == "mcp"] == catalog_mcp
                closed = memory.close()
                assert closed and closed["status"] == "closed"
            print(json.dumps({"status": "passed", "database": dbname,
                              "memory_revision": updated["revision"],
                              "prior_episodes": len(episodes),
                              "persisted_mcp_trace": full_mcp,
                              "persisted_catalog_trace": catalog_mcp,
                              "baseline_memory_calls": baseline_mcp,
                              "catalog_sku": sku}, ensure_ascii=False))
        finally:
            if not dbname.startswith("btc_mcp_probe_"):
                raise RuntimeError("unsafe cleanup database name")
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(dbname)))


if __name__ == "__main__":
    main()
