from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4
from datetime import date
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from eval import run_eval, serve_text_eval
from eval import run_text_paired
from src.agent.live_system import LiveSystemAgent
from src.agent.mcp_gateway import MCPCatalogAdapter, MCPMemoryAdapter
from src.tools import live_backend


def test_runner_routes_date_channel_and_voice_mode() -> None:
    scenario = {
        "customer_phone": "0990000000",
        "reference_date": "2026-10-01",
        "calls": {
            "call_1": {"call_date": "2026-10-20", "modality": "voice"},
            "call_2": {"days_later": 2, "modality": "chat"},
        },
    }
    assert run_eval._scenario_call_dates(scenario) == {
        "call_1": "2026-10-20", "call_2": "2026-10-22",
    }
    payload = run_eval._session_start_payload(scenario, "call_1", "full", str(uuid4()))
    assert payload["call_date"] == "2026-10-20" and payload["channel"] == "voice"
    assert run_eval._input_mode(scenario["calls"]["call_1"]) == "asr_transcript"
    assert run_eval._input_mode(scenario["calls"]["call_2"]) == "chat_teencode"


def test_raw_trace_matches_pending_annotation_schema() -> None:
    trace = run_eval._trace({
        "config": "full", "customer_text": "hoi", "agent_text": "xin chao",
        "tool_calls": [], "metrics": {"chat_ttft_ms": None,
                                       "chat_total_latency_ms": 20},
    }, run_id="r", scenario_id="s", call="call_1", turn=1, brief_ms=5,
       call_date="2026-10-20", channel="voice", customer_input_mode="asr_transcript")
    schema = json.loads(Path("schemas/trace_log.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(trace)
    assert trace["questions"] is None and trace["claims"] is None
    assert trace["tool_calls"] == []


def test_eval_server_uses_role_specific_environment_dsns(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("FULL_DSN", raising=False)
    monkeypatch.delenv("BASELINE_DSN", raising=False)
    values = {"FULL_DSN": "postgresql://host/full", "BASELINE_DSN": "postgresql://host/base",
              "DATABASE_URL": "postgresql://host/dev"}
    assert serve_text_eval._database_url("full", "env", values, "unused") == values["FULL_DSN"]
    assert serve_text_eval._database_url(
        "baseline", "env", values, "unused") == values["BASELINE_DSN"]
    monkeypatch.setattr(serve_text_eval, "ROOT", tmp_path)
    run_dir = tmp_path / "reports/eval/smoke"
    run_dir.mkdir(parents=True)
    (run_dir / "dbs.json").write_text(json.dumps({
        "databases": {"full": "btc_m1_full_smoke", "base": "btc_m1_base_smoke"},
    }), encoding="utf-8")
    from psycopg.conninfo import conninfo_to_dict
    parsed = conninfo_to_dict(serve_text_eval._database_url("full", "manifest", values, "smoke"))
    assert parsed["dbname"] == "btc_m1_full_smoke" and parsed["host"] == "host"


def test_catalog_tool_binding_includes_actual_session_identity() -> None:
    class Gateway:
        def __init__(self):
            self.args = None

        def call(self, server, tool, args):
            self.args = args
            return {"items": []}

    gateway = Gateway()
    adapter = MCPCatalogAdapter(gateway, "call-id", "0990000000", "C001")
    adapter.execute("inventory_check", {"sku": "SKU-1"})
    assert gateway.args == {
        "sku": "SKU-1", "call_id": "call-id", "expected_phone": "0990000000",
        "expected_customer_id": "C001",
    }


def test_full_retrieves_cross_call_memory_while_baseline_does_not() -> None:
    class Gateway:
        def __init__(self):
            self.calls = []

        def call(self, server, tool, args):
            self.calls.append((server, tool, args))
            return {"working_state": {"current_intent": "need"},
                    "recent_episodes": [{"summary": "prior session"}],
                    "history": [], "profile_facts": {}}

    full = LiveSystemAgent.__new__(LiveSystemAgent)
    full.config = "full"
    full._retrieve = lambda: (1, [], {})
    gateway = Gateway()
    full.mcp_memory = MCPMemoryAdapter(gateway, "call-id", "0990000000", "C001")
    result = full.retrieve({})
    assert result["memory_episodes"] == [{"summary": "prior session"}]
    assert gateway.calls[0][1] == "memory_call_brief"

    baseline = LiveSystemAgent.__new__(LiveSystemAgent)
    baseline.config = "baseline_no_memory"
    baseline._retrieve = lambda: (1, [], {})
    baseline.mcp_memory = MCPMemoryAdapter(gateway, "call-id", "0990000000", "C001")
    before = len(gateway.calls)
    result = baseline.retrieve({})
    assert result["memory_episodes"] == []
    assert len(gateway.calls) == before


def test_paired_replay_runs_each_call_in_order_and_closes_it(monkeypatch, tmp_path) -> None:
    observed = []

    def fake_call(endpoint, path, payload, token):
        observed.append((path, payload.get("call_id"), payload.get("call_date")))
        if path == "/sessions/start":
            return {"call_brief": {}}
        if path == "/turn/text":
            return {"config": "full", "customer_text": payload["text"],
                    "agent_text": "ok", "tool_calls": [], "metrics": {}}
        return {"status": "closed"}

    monkeypatch.setattr(run_text_paired, "_call", fake_call)
    scenario = {"scenario_id": "S", "customer_phone": "0990000000", "calls": {
        "call_2": {"call_date": "2026-10-22", "modality": "chat",
                   "customer_turns": ["second"]},
        "call_1": {"call_date": "2026-10-20", "modality": "voice",
                   "customer_turns": ["first"]},
    }}
    result = run_text_paired.replay(scenario, "full", "http://api", "token", "r",
                                    tmp_path)
    assert result["status"] == "complete" and result["calls"] == 2
    starts = [item for item in observed if item[0] == "/sessions/start"]
    assert [item[2] for item in starts] == ["2026-10-20", "2026-10-22"]
    assert [item[0] for item in observed] == [
        "/sessions/start", "/turn/text", "/call/end",
        "/sessions/start", "/turn/text", "/call/end",
    ]


def test_business_policy_search_uses_bound_scenario_date(monkeypatch) -> None:
    captured = {}

    class Knowledge:
        def search(self, request):
            captured["date"] = request.call_date
            return SimpleNamespace(warnings=[], model_view=lambda: {
                "decision": "abstain", "reason": "no_evidence", "safe_evidence": [],
            })

    monkeypatch.setattr(live_backend, "_knowledge_service", lambda _dsn: Knowledge())
    tools = live_backend.LiveTools("unused", "0990000000", str(uuid4()),
                                   date(2026, 10, 20))
    result = tools.execute("policy_search", {"query": "doi tra"})
    assert captured["date"] == date(2026, 10, 20)
    assert result["decision"] == "abstain"


def test_order_trace_records_effective_runtime_arguments() -> None:
    class Tools:
        def __init__(self):
            self.args = None

        def execute(self, name, args):
            self.args = dict(args)
            return {"status": "created", "unit_price_vnd": 1000}

    class Model:
        def run(self, _prompt, call_tool):
            call_tool("order_create", {"sku": "SKU-X", "quantity": 1})
            return "Đã tạo đơn", []

    agent = LiveSystemAgent.__new__(LiveSystemAgent)
    agent.tools = Tools()
    agent.llm = Model()
    agent.call_date = date(2026, 10, 20)
    agent.call_id = "call-id"
    route = SimpleNamespace(path="complex", rewritten_query="đặt mua SKU-X",
                            normalized_query="đặt mua SKU-X", intent="order")
    state = {
        "prompt": "{}", "safe_text": "đặt mua SKU-X", "history": [],
        "profile_facts": {}, "working_state": {}, "route": route,
        "confirm_order": True, "delivery_address": "1 Example Street",
        "request_id": "request-1", "turn": 2,
    }
    result = agent.act(state)
    assert agent.tools.args == result["calls"][0]["args"]
    assert result["calls"][0]["args"] == {
        "sku": "SKU-X", "quantity": 1, "customer_confirmed": True,
        "delivery_address": "1 Example Street", "idempotency_key": "call-id:request-1",
    }
