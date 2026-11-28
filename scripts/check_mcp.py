"""Discover and call one tool on each of the two BTC MCP stdio servers."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


async def inspect_server(module: str, tool: str, arguments: dict,
                         required: tuple[str, ...] = ()) -> dict:
    from mcp import Client, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=["-m", module], cwd=str(ROOT),
    )
    async with Client(stdio_client(params)) as client:
        listed = await asyncio.wait_for(client.list_tools(), timeout=10)
        names = [entry.name for entry in listed.tools]
        if any(name not in names for name in (tool, *required)):
            raise RuntimeError(f"{module}: required tool missing")
        result = await asyncio.wait_for(client.call_tool(tool, arguments), timeout=10)
        if "memory_write_event" in required:
            # A malformed event must be rejected by the contract before any DB call.
            invalid = await asyncio.wait_for(
                client.call_tool("memory_write_event", {"event": {}}), timeout=10,
            )
            if invalid.is_error:
                raise RuntimeError("memory_write_event did not return a contract rejection")
        return {
            "server": module, "discovered": names,
            "call_ok": not result.is_error,
        }


async def run() -> list[dict]:
    return [
        await inspect_server(
            "src.tools.mcp_catalog_server", "catalog_ping", {},
            required=("catalog_search", "inventory_check", "crm_lookup"),
        ),
        await inspect_server("src.tools.mcp_memory_server", "memory_ping", {},
                             required=("memory_preview", "memory_call_brief",
                                       "memory_observe_turn", "memory_close_call",
                                       "memory_write_event")),
    ]


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(run()), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
