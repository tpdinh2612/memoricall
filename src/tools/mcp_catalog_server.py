"""Read-only BTC catalog and CRM MCP server (stdio)."""

from __future__ import annotations

from datetime import date

from src.contracts.btc import BTCMockTools


def create_server():
    from mcp.server import MCPServer

    server = MCPServer("btc-catalog-crm")
    tools = BTCMockTools()

    @server.tool()
    def catalog_search(query: str | None = None, sku: str | None = None) -> dict:
        """Search the BTC product catalog by product text or exact SKU."""
        return tools.execute(
            "catalog.search", {"query": query, "sku": sku},
            call_date=date(2026, 10, 15),
        )

    @server.tool()
    def crm_lookup(phone: str) -> dict:
        """Resolve a customer phone without exposing raw CRM records."""
        result = tools.execute(
            "crm.get_customer", {"phone": phone}, call_date=date(2026, 10, 15),
        )
        return {
            "found": bool(result.get("found")),
            "ambiguous": bool(result.get("ambiguous")),
            "customer_id": result.get("customer_id") if not result.get("ambiguous") else None,
        }

    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
