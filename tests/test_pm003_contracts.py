import copy
import json
from datetime import date
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema import ValidationError as SchemaError
from pydantic import ValidationError

from scripts.generate_contract_fixtures import examples
from scripts.generate_schemas import contracts
from src.contracts.btc import BTCMockTools, export_btc, runtime_call, trace_writes, validate_btc
from src.contracts.conversation import StructuredConversation
from src.contracts.events import FactCommand, MemoryEvent, ToolResult, WriteAck
from src.contracts.records import RepositoryRecord, ToolState
from src.memory.privacy import redact, require_safe

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures/contracts/v1"
CASES = json.loads((FIXTURES / "negative_cases.json").read_text("utf-8"))


def validate(name, payload):
    Draft202012Validator(
        contracts()[name + ".schema.json"], format_checker=FormatChecker()
    ).validate(payload)


def test_conversation_and_request_response_fixtures():
    data = json.loads((FIXTURES / "two_session.json").read_text("utf-8"))
    assert data == examples()
    validate("structured_conversation", data["conversation"])
    StructuredConversation.model_validate_json(json.dumps(data["conversation"]))
    for item in data["flow"]:
        name = "memory_event" if item["kind"] == "event" else "memory_fact_command"
        model = MemoryEvent if item["kind"] == "event" else FactCommand
        validate(name, item["request"])
        assert (
            model.model_validate_json(json.dumps(item["request"])).model_dump(mode="json")
            == item["request"]
        )
        validate("memory_write_ack", item["expected"])
        WriteAck.model_validate_json(json.dumps(item["expected"]))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_negative_contract_fixtures(case):
    payload = copy.deepcopy(examples()["conversation"])
    target = payload
    for key in case["path"][:-1]:
        target = target[key]
    if case.get("delete"):
        del target[case["path"][-1]]
    else:
        target[case["path"][-1]] = case["value"]
    with pytest.raises(ValidationError):
        StructuredConversation.model_validate_json(json.dumps(payload))
    if case["schema_rejects"]:
        with pytest.raises(SchemaError):
            validate("structured_conversation", payload)


@pytest.mark.parametrize("name", ["call_brief", "handoff_brief", "trace_log"])
def test_btc_samples_and_missing_required(name):
    payload = json.loads((FIXTURES / "btc_samples.json").read_text("utf-8"))[name]
    validate_btc(name, payload)
    schema = json.loads((ROOT / f"data/btc/schemas/{name}.schema.json").read_text("utf-8"))
    for field in schema["required"]:
        bad = dict(payload)
        del bad[field]
        with pytest.raises(SchemaError):
            validate_btc(name, bad)
    assert "0901234567" not in json.dumps(export_btc(name, payload))


def test_runtime_excludes_evaluator_and_uses_asr_business_date():
    scenario = json.loads((FIXTURES / "btc_samples.json").read_text("utf-8"))["scenario"]
    value = runtime_call(scenario, "call_2")
    assert value["customer_turns"] == ["tăng lên sáu chịu"]
    assert value["call_date"] == "2026-10-16"
    assert value["input_mode"] == "asr_transcript"
    assert not set(value) & {
        "success_if",
        "memory_expectation",
        "ground_truth_facts",
        "must_not_ask",
    }


@pytest.mark.parametrize(
    "name,args",
    [
        ("catalog.search", {}),
        ("inventory.check", {"sku": "UNKNOWN"}),
        ("pricing.get_quote", {"sku": "UNKNOWN"}),
        ("crm.get_customer", {"phone": "0000000000"}),
    ],
)
def test_mock_adapter_preserves_btc_logic(name, args):
    tools = BTCMockTools()
    raw = getattr(tools.module, tools.NAMES[name])(**args)
    assert tools.execute(name, args, call_date=date(2026, 10, 15)) == raw


def test_btc_tool_names_and_argument_parity():
    import inspect

    tools = BTCMockTools()
    registry = json.loads((ROOT / "data/btc/schemas/tools.schema.json").read_text("utf-8"))
    for entry in registry["tools"]:
        if entry["name"] not in tools.NAMES:
            continue
        params = inspect.signature(getattr(tools.module, tools.NAMES[entry["name"]])).parameters
        assert set(entry["input"]) <= set(params) | {"on"}


def test_tool_failure_shape_and_nested_export():
    with pytest.raises(ValidationError):
        ToolResult(
            result=ToolState(tool_call_id="TC", name="order.create", status="error", order_id="OD")
        )
    raw = {
        "tool_calls": [
            {
                "args": {"customer_phone": "0901234567"},
                "result": {"internal_price": 100, "address": "HCM"},
            }
        ],
        "summary": "STK 123456789012",
    }
    output = json.dumps(redact(raw))
    assert "0901234567" not in output and "123456789012" not in output and "HCM" not in output
    trace = json.loads((FIXTURES / "btc_samples.json").read_text("utf-8"))["trace_log"]
    trace["tool_calls"] = [
        {
            "name": "crm.get_customer",
            "args": {"phone": "0901234567"},
            "result": {"name": "PRIVATE_NAME"},
        }
    ]
    safe = export_btc("trace_log", trace)
    assert safe["tool_calls"][0]["name"] == "crm.get_customer"
    assert safe["tool_calls"][0]["result"]["name"] == "[REDACTED]"


def test_legacy_memory_records_remain_accepted():
    cases = json.loads((ROOT / "fixtures/memory/v1/records.json").read_text("utf-8"))
    for case in cases:
        if case["valid"]:
            RepositoryRecord.model_validate_json(json.dumps(case["payload"]))


def test_duplicate_trace_does_not_claim_new_write():
    ack = WriteAck(event_id="E", status="duplicate", revision=1)
    assert trace_writes(ack) == []


def test_uuid_with_numeric_groups_is_not_pii_but_adjacent_phone_is():
    run_id = "test-92192469-5859-4e16-8e49-1cc8f7e20473"
    require_safe({"run_id": run_id})
    assert redact(run_id) == run_id
    assert redact(run_id + " phone 090-123-4567") == run_id + " phone [REDACTED]"
    for text in ("STK 1234-5678-9012", "CCCD 012345678901", "phone 090.123.4567"):
        with pytest.raises(ValueError, match="PII_UNMASKED"):
            require_safe(text)


def test_address_redaction_distinguishes_policy_terms_from_customer_addresses():
    for text in (
        "Vùng được xác định theo địa chỉ giao hàng, không theo đầu số.",
        "Xác nhận sản phẩm, số lượng, địa chỉ, phương thức thanh toán.",
    ):
        require_safe(text)
        assert redact(text) == text
    for text in ("địa chỉ: 123 Main St.", "địa chỉ 123 Main St.",
                 "giao tới số 12 Nguyễn Trãi"):
        with pytest.raises(ValueError, match="PII_UNMASKED"):
            require_safe(text)
        assert "123 Main" not in redact(text)


@pytest.mark.parametrize("day", [date(2026, 10, 15), date(2026, 10, 30)])
def test_real_quote_inventory_and_mock_state_isolation(day):
    tools = BTCMockTools()
    other = BTCMockTools()
    sku = "SKU-AP-PRO"
    for name in ("pricing.get_quote", "inventory.check"):
        raw = getattr(tools.module, tools.NAMES[name])(sku=sku, on=day.isoformat())
        assert tools.execute(name, {"sku": sku}, call_date=day) == raw
    result = tools.execute(
        "schedule.callback",
        {"customer_phone": "0901234567", "callback_at": "2026-10-26T09:00"},
        call_date=day,
    )
    assert result["callback_at"].startswith("2026-10-27")
    assert len(tools.module._CALLBACKS) == 1 and not other.module._CALLBACKS
