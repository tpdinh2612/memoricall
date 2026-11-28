"""Read-only MCP adapter over the live PostgreSQL business tools."""

from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import UUID, uuid4

import psycopg

from dotenv import load_dotenv

from src.tools.live_backend import LiveTools

ROOT = Path(__file__).resolve().parents[2]


def _tools(phone: str = "", call_id: str | None = None) -> LiveTools | None:
    load_dotenv(ROOT / ".env", override=False)
    dsn = os.getenv("DATABASE_URL")
    return LiveTools(dsn, phone, call_id or str(uuid4())) if dsn else None


def create_server():
    from mcp.server import MCPServer

    server = MCPServer("btc-catalog-crm")

    @server.tool()
    def catalog_ping() -> dict:
        """Report adapter configuration without claiming a database read."""
        load_dotenv(ROOT / ".env", override=False)
        return {"server": "btc-catalog-crm", "configured": bool(os.getenv("DATABASE_URL"))}

    @server.tool()
    def catalog_search(query: str | None = None, sku: str | None = None) -> dict:
        """Search current product records; prices retain snapshot dates."""
        reader = _tools()
        if reader is None:
            return {"error": "database_unconfigured", "items": []}
        if sku and not re.fullmatch(r"SKU-[A-Za-z0-9-]{2,40}", sku, re.IGNORECASE):
            return {"error": "invalid_sku", "items": []}
        return reader.execute("catalog_search", {"query": sku or query or ""})

    @server.tool()
    def inventory_check(sku: str) -> dict:
        """Read current stock snapshot for one exact SKU."""
        if not re.fullmatch(r"SKU-[A-Za-z0-9-]{2,40}", sku, re.IGNORECASE):
            return {"error": "invalid_sku", "found": False}
        reader = _tools()
        if reader is None:
            return {"error": "database_unconfigured", "found": False}
        return reader.execute("inventory_check", {"sku": sku})

    @server.tool()
    def crm_lookup(call_id: str, expected_phone: str,
                   expected_customer_id: str | None = None) -> dict:
        """Resolve only the customer bound to the caller's live session."""
        if not re.fullmatch(r"0[0-9]{9}", expected_phone):
            return {"error": "invalid_phone", "found": False}
        try:
            call_id = str(UUID(call_id))
        except ValueError:
            return {"error": "invalid_call_id", "found": False}
        reader = _tools(expected_phone, call_id)
        if reader is None:
            return {"error": "database_unconfigured", "found": False}
        with psycopg.connect(reader.dsn) as conn:
            row = conn.execute("SELECT phone,customer_id FROM live_calls WHERE call_id=%s",
                               (call_id,)).fetchone()
        if not row:
            return {"error": "call_not_found", "found": False}
        if row != (expected_phone, expected_customer_id):
            return {"error": "identity_mismatch", "found": False}
        return reader.execute("crm_get_customer", {})

    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
