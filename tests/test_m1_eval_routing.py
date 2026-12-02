from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4
from datetime import date
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from eval import run_eval, serve_text_eval
from eval import prepare_text_eval
from eval import run_text_paired
from src.agent.live_system import (LiveSystemAgent, _openai_tools,
                                   ModelConfig, NativeToolModel,
                                   _provider_safe_tool_result)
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
        "tool_calls": [], "metrics": {"chat_ttft_ms": 12,
                                       "chat_total_latency_ms": 20},
    }, run_id="r", scenario_id="s", call="call_1", turn=1, brief_ms=5,
       call_date="2026-10-20", channel="voice", customer_input_mode="asr_transcript")
    schema = json.loads(Path("schemas/trace_log.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(trace)
    assert trace["questions"] is None and trace["claims"] is None
    assert trace["tool_calls"] == []
    assert trace["latency"]["ttft_ms"] == trace["latency"]["total_ms"] == 20
    assert trace["latency"]["provider_first_text_ms"] == 12


def test_reference_input_excludes_exactly_three_warmup_rows():
    rows = [{"turn": n, "latency": {"ttft_ms": n, "total_ms": n + 10,
                                     "ttfa_ms": None},
             "call_brief_latency_ms": n + 20} for n in range(1, 6)]
    result = run_eval._reference_rows_with_warmup_excluded(rows)
    assert [row["latency"]["ttft_ms"] for row in result] == [None, None, None, 4, 5]
    assert [row["latency"]["total_ms"] for row in result] == [None, None, None, 14, 15]
    assert [row["call_brief_latency_ms"] for row in result] == [None, None, None, 24, 25]
    assert rows[0]["latency"]["ttft_ms"] == 1  # source trace remains unchanged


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


def test_local_vllm_provider_is_loopback_only_and_uses_responses(monkeypatch) -> None:
    monkeypatch.setenv("LOCAL_LLM_MODEL", "Qwen/Qwen3-8B")
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    config = ModelConfig.from_env("local_vllm")
    model = NativeToolModel(config)
    url, headers = model._responses_endpoint()
    assert url == "http://127.0.0.1:8000/v1/responses"
    assert headers["Authorization"] == "Bearer local-only"
    assert config.model == "Qwen/Qwen3-8B"
    model.client.close()


def test_local_vllm_rejects_non_loopback_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "https://provider.example/v1")
    try:
        ModelConfig.from_env("local_vllm")
    except ValueError as error:
        assert "loopback" in str(error)
    else:
        raise AssertionError("non-local inference endpoints must fail closed")


def test_eval_server_reloads_openai_key_from_dotenv(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "stale-inherited-test-key")
    monkeypatch.setenv("OPENAI_MODEL", "stale-test-model")
    serve_text_eval._load_runtime_environment(
        {"OPENAI_API_KEY": "fresh-dotenv-test-key"}, "openai")
    assert __import__("os").environ["OPENAI_API_KEY"] == "fresh-dotenv-test-key"
    assert __import__("os").environ["OPENAI_MODEL"] == "gpt-5-nano"
    assert __import__("os").environ["LLM_PROVIDER"] == "openai"


def test_tool_results_redact_direct_identifiers_before_provider_return() -> None:
    result = _provider_safe_tool_result({
        "customer": {"name": "Synthetic Customer", "phone": "0900000001"},
        "orders": [{"order_id": "OD-SYNTHETIC", "address": "Synthetic Street 1",
                    "lines": [{"sku": "SKU-X", "quantity": 1}]}],
    })
    assert result["customer"] == {"name": "[REDACTED]", "phone": "[REDACTED]"}
    assert result["orders"][0]["address"] == "[REDACTED]"
    assert result["orders"][0]["order_id"] == "OD-SYNTHETIC"
    assert result["orders"][0]["lines"][0]["sku"] == "SKU-X"


def test_openai_quote_order_tool_schema_is_strict_and_item_typed(monkeypatch) -> None:
    monkeypatch.setenv("M1_EVAL_MODE", "1")
    tools = {tool["name"]: tool for tool in _openai_tools()}
    lines = tools["pricing_quote_order"]["parameters"]["properties"]["lines"]
    assert lines["type"] == "array"
    assert lines["items"]["type"] == "object"
    assert lines["items"]["required"] == ["sku", "qty"]
    assert lines["items"]["additionalProperties"] is False
    assert tools["pricing_quote_order"]["parameters"]["additionalProperties"] is False


def test_prepare_resume_counts_public_sample_scenario_filenames(tmp_path) -> None:
    (tmp_path / "sample_a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "sample_b.json").write_text("{}", encoding="utf-8")
    (tmp_path / "_manifest.json").write_text("{}", encoding="utf-8")
    assert prepare_text_eval._scenario_count(tmp_path) == 2


def test_prepared_database_manifests_do_not_block_first_replay(tmp_path) -> None:
    (tmp_path / "dbs.json").write_text("{}", encoding="utf-8")
    (tmp_path / "rag_snapshot_manifest.json").write_text("{}", encoding="utf-8")
    assert not run_eval._has_execution_artifacts(tmp_path)
    (tmp_path / "journal.jsonl").write_text("", encoding="utf-8")
    assert run_eval._has_execution_artifacts(tmp_path)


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
