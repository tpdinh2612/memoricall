"""Discover and call one tool on each of the two BTC MCP stdio servers."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


async def inspect_server(module: str, tool: str, arguments: dict) -> dict:
    from mcp import Client, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=["-m", module], cwd=str(ROOT),
    )
    async with Client(stdio_client(params)) as client:
        listed = await asyncio.wait_for(client.list_tools(), timeout=10)
        names = [entry.name for entry in listed.tools]
        if tool not in names:
            raise RuntimeError(f"{module}: missing {tool}")
        result = await asyncio.wait_for(client.call_tool(tool, arguments), timeout=10)
        return {
            "server": module, "discovered": names,
            "call_ok": not result.is_error,
        }


async def run() -> list[dict]:
    return [
        await inspect_server(
            "src.tools.mcp_catalog_server", "catalog_search",
            {"sku": "SKU-AP-X"},
        ),
        await inspect_server("src.tools.mcp_memory_server", "memory_ping", {}),
    ]


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(run()), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
