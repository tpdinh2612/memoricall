"""Generate internal JSON Schema contracts; never overwrite BTC files."""

import argparse
import json
from pathlib import Path

from src.contracts.context import ContextPacket, ContextRead
from src.contracts.conversation import StructuredConversation
from src.contracts.events import FactCommand, MemoryEvent, WriteAck
from src.contracts.records import RepositoryRecord
from src.contracts.services import DeleteMemoryAck, DeleteMemoryRequest, PolicyResult
from src.memory.freshness import FreshnessConfig
from src.memory.models import IdentityRequest, IdentityResult, MemoryRecord
from src.memory.policy import WritePolicyConfig

ROOT = Path(__file__).resolve().parents[1]


def contracts() -> dict[str, dict]:
    result = {}
    for filename, model in [
        ("memory_record", RepositoryRecord),
        ("memory_record_legacy", MemoryRecord),
        ("identity_request", IdentityRequest),
        ("identity_result", IdentityResult),
        ("structured_conversation", StructuredConversation),
        ("memory_event", MemoryEvent),
        ("memory_fact_command", FactCommand),
        ("memory_write_ack", WriteAck),
        ("context_read", ContextRead),
        ("context_packet", ContextPacket),
        ("memory_policy_result", PolicyResult),
        ("delete_memory_request", DeleteMemoryRequest),
        ("delete_memory_ack", DeleteMemoryAck),
        ("freshness_config", FreshnessConfig),
        ("write_policy_config", WritePolicyConfig),
    ]:
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"urn:telesale:{filename}:1.0"
        # Model after-validators are not represented automatically in JSON Schema.
        # Mirror field-level value rules; cross-record/time comparisons stay in Python/SQL.
        if "Fact" in schema.get("$defs", {}):
            fact = schema["$defs"]["Fact"]
            types = {
                "budget_vnd": {"type": "integer", "minimum": 0},
                "room_area_m2": {"type": "number", "exclusiveMinimum": 0},
                "has_children": {"type": "boolean"},
            }
            fact["allOf"] = [
                {
                    "if": {"properties": {"key": {"const": key}}},
                    "then": {"properties": {"value": value_schema}},
                }
                for key, value_schema in types.items()
            ]
            fact["allOf"].append(
                {
                    "if": {"properties": {"key": {"not": {"enum": list(types)}}}},
                    "then": {"properties": {"value": {"type": "string", "pattern": r"\S"}}},
                }
            )
            fact["allOf"].append(
                {
                    "if": {"properties": {"key": {"const": "order_id"}}},
                    "then": {
                        "properties": {
                            "source": {"properties": {"kind": {"enum": ["seed", "tool"]}}}
                        }
                    },
                }
            )
        if "CandidateFact" in schema.get("$defs", {}):
            candidate = schema["$defs"]["CandidateFact"]
            typed = {
                "budget_vnd": ({"type": "integer", "minimum": 0}, {"const": "VND"}),
                "room_area_m2": ({"type": "number", "exclusiveMinimum": 0}, {"const": "m2"}),
                "has_children": ({"type": "boolean"}, {"type": "null"}),
            }
            candidate["allOf"] = [
                {
                    "if": {"properties": {"key": {"const": key}}},
                    "then": {
                        "properties": {"value": v, "unit": u},
                        "required": ["unit"] if key != "has_children" else [],
                    },
                }
                for key, (v, u) in typed.items()
            ]
            candidate["allOf"].append(
                {
                    "if": {"properties": {"key": {"not": {"enum": list(typed)}}}},
                    "then": {
                        "properties": {
                            "value": {"type": "string", "pattern": r"\S"},
                            "unit": {"type": "null"},
                        }
                    },
                }
            )
            fact["allOf"].append(
                {
                    "if": {
                        "properties": {
                            "key": {"enum": ["budget_vnd", "room_area_m2", "selected_product"]}
                        }
                    },
                    "then": {"properties": {"scope_id": {"pattern": r"^need:\S+$"}}},
                }
            )
        for name in ["IdentityMapping"]:
            if name in schema.get("$defs", {}):
                schema["$defs"][name]["allOf"] = [
                    {
                        "if": {"properties": {"kind": {"const": "phone"}}},
                        "then": {"properties": {"value": {"pattern": r"^0[0-9]{9}$"}}},
                    }
                ]
        result[f"{filename}.schema.json"] = schema
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    target = ROOT / "schemas"
    target.mkdir(exist_ok=True)
    for name, schema in contracts().items():
        path = target / name
        content = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise SystemExit(f"schema drift: {name}")
        else:
            path.write_text(content, encoding="utf-8")
    print("Internal schema contracts verified" if args.check else "Internal schemas generated")


if __name__ == "__main__":
    main()
