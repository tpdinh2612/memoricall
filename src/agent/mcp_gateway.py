"""Persistent, synchronous-facing MCP connections for the live LangGraph path."""

from __future__ import annotations

import asyncio
import json
import sys
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AsyncExitStack
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
_SERVERS = {
    "memory": ("src.tools.mcp_memory_server", {
        "memory_ping", "memory_preview", "memory_call_brief",
        "memory_observe_turn", "memory_close_call",
    }),
    "catalog": ("src.tools.mcp_catalog_server", {
        "catalog_ping", "catalog_search", "inventory_check", "crm_lookup",
    }),
}


class MCPCallError(RuntimeError):
    """A failed MCP boundary; callers must not bypass it with a direct DB call."""


class MCPToolResult(dict):
    """Business result with transport evidence outside provider-visible JSON keys."""

    def __init__(self, data: dict[str, Any], server: str, tool: str) -> None:
        super().__init__(data)
        self.mcp_server = server
        self.mcp_tool = tool


class LiveMCPGateway:
    def __init__(self, dsn: str, *, timeout_seconds: float = 8.0) -> None:
        self.dsn = dsn
        self.timeout_seconds = timeout_seconds
        self._lock = Lock()
        self._ready = Event()
        self._thread: Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._clients: dict[str, Any] = {}
        self._startup_error: BaseException | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = Thread(target=self._run, name="btc-live-mcp", daemon=True)
                self._thread.start()
        if not self._ready.wait(timeout=max(90.0, self.timeout_seconds * 12)):
            self.close()
            raise MCPCallError("MCP_START_TIMEOUT")
        if self._startup_error or not self._thread or not self._thread.is_alive():
            raise MCPCallError("MCP_START_FAILED") from self._startup_error

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)

        async def serve() -> None:
            self._stop_event = asyncio.Event()
            try:
                from mcp import Client, StdioServerParameters

                async with AsyncExitStack() as stack:
                    for key, (module, required) in _SERVERS.items():
                        params = StdioServerParameters(
                            command=sys.executable, args=["-m", module], cwd=str(ROOT),
                            env={"DATABASE_URL": self.dsn},
                        )
                        startup_timeout = max(30.0, self.timeout_seconds * 4)
                        client = await asyncio.wait_for(
                            stack.enter_async_context(Client(params)), startup_timeout,
                        )
                        listed = await asyncio.wait_for(client.list_tools(), startup_timeout)
                        if not required.issubset({tool.name for tool in listed.tools}):
                            raise MCPCallError(f"MCP_TOOLS_MISSING:{key}")
                        self._clients[key] = client
                    self._ready.set()
                    await self._stop_event.wait()
            except BaseException as exc:
                self._startup_error = exc
                self._ready.set()
            finally:
                self._clients.clear()
                self._ready.set()

        try:
            loop.run_until_complete(serve())
        finally:
            loop.close()
            self._loop = None

    def call(self, server: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.start()
        client = self._clients.get(server)
        loop = self._loop
        if client is None or loop is None:
            raise MCPCallError("MCP_DISCONNECTED")

        async def invoke() -> dict[str, Any]:
            result = await asyncio.wait_for(
                client.call_tool(tool, arguments, read_timeout_seconds=self.timeout_seconds),
                self.timeout_seconds,
            )
            if result.is_error:
                raise MCPCallError("MCP_TOOL_ERROR")
            data = result.structured_content
            if data is None and result.content and result.content[0].type == "text":
                data = json.loads(result.content[0].text)
            if not isinstance(data, dict):
                raise MCPCallError("MCP_INVALID_RESULT")
            return data

        future = asyncio.run_coroutine_threadsafe(invoke(), loop)
        try:
            return future.result(timeout=self.timeout_seconds + 1)
        except FutureTimeout:
            future.cancel()
            raise MCPCallError("MCP_TIMEOUT") from None
        except MCPCallError:
            raise
        except Exception:
            raise MCPCallError("MCP_DISCONNECTED") from None

    def close(self) -> None:
        loop, stop = self._loop, self._stop_event
        if loop and stop and loop.is_running():
            loop.call_soon_threadsafe(stop.set)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=max(15.0, self.timeout_seconds * 2))
        if self._thread and self._thread.is_alive():
            raise MCPCallError("MCP_STOP_TIMEOUT")

    def __enter__(self) -> LiveMCPGateway:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class MCPMemoryAdapter:
    def __init__(self, gateway: LiveMCPGateway, call_id: str, phone: str,
                 customer_id: str | None) -> None:
        self.gateway, self.call_id = gateway, call_id
        self.phone, self.customer_id = phone, customer_id
        self.last_skipped = False
        self.last_writes: list[dict[str, Any]] = []

    def _binding(self) -> dict[str, Any]:
        return {"call_id": self.call_id, "expected_phone": self.phone,
                "expected_customer_id": self.customer_id}

    def read(self) -> tuple[dict, list[dict]]:
        result = self.read_context()
        return result["working_state"], result["recent_episodes"]

    def read_context(self) -> dict:
        result = self.gateway.call("memory", "memory_call_brief", self._binding())
        if result.get("error"):
            raise MCPCallError(f"MEMORY_READ_REJECTED:{result['error']}")
        self.last_skipped = bool(result.get("memory_skipped"))
        return result

    def observe(self, turn: int, text: str, intent: str, input_mode: str,
                facts: dict[str, str] | None = None) -> dict:
        result = self.gateway.call("memory", "memory_observe_turn", {
            **self._binding(), "turn": turn, "text": text, "intent": intent,
            "input_mode": input_mode, "facts": facts or {},
        })
        if result.get("error"):
            raise MCPCallError(f"MEMORY_WRITE_REJECTED:{result['error']}")
        self.last_skipped = bool(result.get("memory_skipped"))
        self.last_writes = result.get("memory_writes", [])
        return result["working_state"]

    def close(self) -> dict | None:
        result = self.gateway.call("memory", "memory_close_call", self._binding())
        if result.get("error"):
            raise MCPCallError(f"MEMORY_CLOSE_REJECTED:{result['error']}")
        return result.get("working_state")


class MCPCatalogAdapter:
    def __init__(self, gateway: LiveMCPGateway, call_id: str, phone: str,
                 customer_id: str | None) -> None:
        self.gateway, self.call_id = gateway, call_id
        self.phone, self.customer_id = phone, customer_id

    def _binding(self) -> dict[str, Any]:
        return {"call_id": self.call_id, "expected_phone": self.phone,
                "expected_customer_id": self.customer_id}

    def execute(self, name: str, args: dict[str, Any]) -> MCPToolResult:
        if name == "catalog_search":
            tool, payload = "catalog_search", {"query": str(args.get("query", ""))}
        elif name == "inventory_check":
            tool, payload = "inventory_check", {"sku": str(args.get("sku", ""))}
        elif name == "crm_get_customer":
            tool = "crm_lookup"
            payload = {"call_id": self.call_id, "expected_phone": self.phone,
                       "expected_customer_id": self.customer_id}
        else:
            raise ValueError("MCP_CATALOG_TOOL_NOT_ALLOWED")
        if name in {"catalog_search", "inventory_check"}:
            payload.update(self._binding())
        result = self.gateway.call("catalog", tool, payload)
        if result.get("error") in {"call_not_found", "identity_mismatch",
                                    "session_identity_unavailable"}:
            raise MCPCallError("MCP_IDENTITY_MISMATCH")
        return MCPToolResult(result, "catalog", tool)
