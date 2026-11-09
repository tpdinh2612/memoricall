"""Optional MCP catalog route for the scenario agent."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from src.tools.scenario_backend import ScenarioTools

ROOT = Path(__file__).resolve().parents[2]


class MCPCatalogTools(ScenarioTools):
    def execute(
        self, name: str, args: dict[str, Any], *, call_date: date,
    ) -> dict[str, Any]:
        if name != "catalog.search":
            return super().execute(name, args, call_date=call_date)
        return asyncio.run(self._catalog(args))

    @staticmethod
    async def _catalog(args: dict[str, Any]) -> dict[str, Any]:
        from mcp import Client, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "src.tools.mcp_catalog_server"],
            cwd=str(ROOT),
        )
        try:
            async with Client(stdio_client(params)) as client:
                listed = await asyncio.wait_for(client.list_tools(), timeout=10)
                if "catalog_search" not in {tool.name for tool in listed.tools}:
                    return {"error": "mcp_tool_missing"}
                result = await asyncio.wait_for(
                    client.call_tool(
                        "catalog_search",
                        {k: v for k, v in args.items() if k in {"query", "sku"} and v is not None},
                    ),
                    timeout=10,
                )
                if result.is_error:
                    return {"error": "mcp_call_error"}
                if result.content and hasattr(result.content[0], "text"):
                    value = json.loads(result.content[0].text)
                    return value if isinstance(value, dict) else {"error": "mcp_invalid_result"}
                return {"error": "mcp_invalid_result"}
        except Exception:
            return {"error": "mcp_unavailable"}
