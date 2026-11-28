"""MCP transport, identity and failure behavior without provider or database access."""

from __future__ import annotations

import asyncio
from threading import Thread
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.agent import api
from src.agent.live_system import LiveSystemAgent
from src.agent.mcp_gateway import (MCPCatalogAdapter, MCPCallError,
                                   MCPMemoryAdapter, MCPToolResult, LiveMCPGateway)
from src.tools import mcp_memory_server


class FakeGateway:
    def __init__(self, result: dict | None = None) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.result = result or {}

    def call(self, server: str, tool: str, args: dict) -> dict:
        self.calls.append((server, tool, args))
        return self.result


def test_baseline_never_calls_cross_session_memory() -> None:
    agent = LiveSystemAgent.__new__(LiveSystemAgent)
    agent.config = "baseline_no_memory"
    agent._retrieve = lambda: (1, [], {})
    gateway = FakeGateway()
    agent.mcp_memory = MCPMemoryAdapter(gateway, str(uuid4()), "0990000000", "C001")
    result = agent.retrieve({})
    assert result["memory_episodes"] == []
    assert result["mcp_events"] == []
    assert gateway.calls == []


def test_context_api_uses_mcp_only_for_full(monkeypatch: pytest.MonkeyPatch) -> None:
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def execute(self, statement, *_):
            if "array_agg(DISTINCT import_customer_id)" in statement:
                self.row = ([],)
            elif "SELECT customer_id,name FROM live_customers" in statement:
                self.row = ("C001", "Minh")
            else:
                self.row = []
            return self

        def fetchone(self):
            return self.row

        def fetchall(self):
            return self.row

    gateway = FakeGateway({
        "status": "resolved", "customer_id": "C001", "honorific": "anh",
        "previous": {"date": "2026-11-26", "summary": "Đã hỏi sản phẩm",
                     "outcome": None},
        "profile_facts": {"room_area_m2": "25"}, "timeline": [],
    })
    monkeypatch.setattr(api, "_authorize", lambda *_: None)
    monkeypatch.setattr(api, "_gateway", lambda: gateway)
    monkeypatch.setattr(api.psycopg, "connect", lambda *_: Connection())
    monkeypatch.setattr(api.LiveTools, "customer_id", lambda *_: "C001")
    monkeypatch.setenv("DATABASE_URL", "fake")
    call_id = str(uuid4())
    full = api.customer_context("0990000000", call_id, "full", "token")
    assert full["profile_facts"] == {"room_area_m2": "25"}
    assert full["execution_trace"][0]["mcp_tool"] == "memory_preview"
    assert gateway.calls[0][1] == "memory_preview"
    baseline = api.customer_context("0990000000", call_id, "baseline_no_memory", "token")
    assert baseline["profile_facts"] == {}
    assert baseline["execution_trace"] == []
    assert len(gateway.calls) == 1


def test_memory_adapter_binds_call_to_phone_and_customer() -> None:
    gateway = FakeGateway({"working_state": {"revision": 1}, "recent_episodes": []})
    call_id = str(uuid4())
    adapter = MCPMemoryAdapter(gateway, call_id, "0990000000", "C001")
    assert adapter.read()[0]["revision"] == 1
    assert gateway.calls == [("memory", "memory_call_brief", {
        "call_id": call_id, "expected_phone": "0990000000", "expected_customer_id": "C001",
    })]
    gateway.result = {"error": "identity_mismatch"}
    with pytest.raises(MCPCallError, match="identity_mismatch"):
        adapter.read()


def test_memory_server_rejects_other_customer_before_read(monkeypatch: pytest.MonkeyPatch) -> None:
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def execute(self, *_):
            return SimpleNamespace(fetchone=lambda: ("0990000000", "C001", None))

    monkeypatch.setattr(mcp_memory_server.psycopg, "connect", lambda *_: Connection())
    phone, error = mcp_memory_server._bound_call(
        "fake", str(uuid4()), "0990000000", "C002",
    )
    assert phone is None and error == "identity_mismatch"


def test_memory_fact_projection_keeps_only_safe_slots() -> None:
    assert mcp_memory_server._project_facts({
        "room_area_m2": "25", "sku": "SKU-AP-X", "color": "xanh",
        "phone": "0990000000", "size": "0990000000", "budget_vnd": "private",
    }) == {"room_area_m2": "25", "sku": "SKU-AP-X", "color": "xanh"}


def test_catalog_adapter_marks_actual_mcp_result() -> None:
    gateway = FakeGateway({"items": [{"sku": "SKU-AB"}]})
    adapter = MCPCatalogAdapter(gateway, str(uuid4()), "0990000000", "C001")
    result = adapter.execute("catalog_search", {"query": "SKU-AB"})
    assert isinstance(result, MCPToolResult)
    assert result.mcp_server == "catalog" and result.mcp_tool == "catalog_search"
    assert gateway.calls[0][1] == "catalog_search"


@pytest.mark.parametrize("behavior,expected", [
    ("disconnect", "MCP_DISCONNECTED"), ("timeout", "MCP_TIMEOUT"),
])
def test_gateway_never_bypasses_disconnect_or_timeout(
    monkeypatch: pytest.MonkeyPatch, behavior: str, expected: str,
) -> None:
    class Client:
        async def call_tool(self, *_args, **_kwargs):
            if behavior == "disconnect":
                raise ConnectionError("server exited")
            await asyncio.sleep(1)

    loop = asyncio.new_event_loop()
    thread = Thread(target=loop.run_forever, daemon=True)
    thread.start()
    gateway = LiveMCPGateway("fake", timeout_seconds=0.05)
    monkeypatch.setattr(gateway, "start", lambda: None)
    gateway._loop = loop
    gateway._clients = {"catalog": Client()}
    try:
        with pytest.raises(MCPCallError, match=expected):
            gateway.call("catalog", "catalog_search", {"query": "A"})
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=2)
        loop.close()
