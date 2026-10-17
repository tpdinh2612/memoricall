"""BTC schema validation and explicit runtime/evaluator/export boundaries."""

import importlib.util
import inspect
import json
from datetime import date, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.contracts.events import WriteAck
from src.memory.privacy import redact

ROOT = Path(__file__).resolve().parents[2]


def validate_btc(name: str, payload: dict) -> None:
    if name not in {"call_brief", "handoff_brief", "trace_log"}:
        raise ValueError("UNKNOWN_BTC_SCHEMA")
    schema = json.loads((ROOT / f"data/btc/schemas/{name}.schema.json").read_text("utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)


def export_btc(name: str, payload: dict) -> dict:
    """Validate raw local contract first; redacted exports may differ (phone pattern)."""
    validate_btc(name, payload)
    return redact(payload)


def trace_writes(ack: WriteAck) -> list[dict]:
    # Replay is not a new mutation. facts_used must be supplied by actual agent usage.
    if ack.status != "applied":
        return []
    return [redact(w.model_dump(exclude={"schema_version", "fact_id"})) for w in ack.writes]


def runtime_call(scenario: dict, call: str) -> dict:
    """Allowlist BTC runtime input. Expected/ground-truth labels never cross this boundary."""
    value = scenario["calls"][call]
    asr = "customer_turns_asr" in value
    current = date(2026, 10, 15)
    for name in ("call_1", "call_2", "call_3"):
        if name not in scenario["calls"]:
            continue
        item = scenario["calls"][name]
        current = (
            date.fromisoformat(item["call_date"])
            if "call_date" in item
            else current + timedelta(days=item.get("days_later", 0))
        )
        if name == call:
            break
    return {
        "scenario_id": scenario["scenario_id"],
        "call": call,
        "channel": value.get("channel", "hotline"),
        "call_date": current.isoformat(),
        "input_mode": value.get("input_mode", "asr_transcript" if asr else "clean"),
        "customer_turns": value["customer_turns_asr"] if asr else value["customer_turns"],
    }


class BTCMockTools:
    """Local fixture adapter, separate mock state per instance/config.

    This is not AGT-002's registry or an MCP server. Raw execute results retain BTC
    parity; model/export views must pass the redaction boundary separately.
    """

    NAMES = {
        "crm.get_customer": "crm_get_customer",
        "catalog.search": "catalog_search",
        "inventory.check": "inventory_check",
        "pricing.get_quote": "pricing_get_quote",
        "order.create": "order_create",
        "order.status": "order_status",
        "order.update": "order_update",
        "schedule.callback": "schedule_callback",
        "handoff.transfer": "handoff_transfer",
    }

    def __init__(self):
        spec = importlib.util.spec_from_file_location(
            "btc_fixture_tools", ROOT / "data/btc/eval/mock_tools.py"
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("BTC_TOOLS_UNAVAILABLE")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def execute(self, name: str, args: dict, *, call_date: date) -> dict:
        if name not in self.NAMES:
            raise ValueError("UNKNOWN_TOOL")
        fn = getattr(self.module, self.NAMES[name])
        values = dict(args)
        # The reference CRM/catalog signatures do not accept `on`.
        if "on" in inspect.signature(fn).parameters:
            if "on" in values and values["on"] != call_date.isoformat():
                raise ValueError("CALL_DATE_MISMATCH")
            values["on"] = call_date.isoformat()
        else:
            values.pop("on", None)
        if name == "handoff.transfer":
            validate_btc("handoff_brief", values["brief"])
        return fn(**values)
