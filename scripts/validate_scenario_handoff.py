"""Validate authoring files and RAG contracts without running NLP, DB or LLM."""

import argparse
import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema import ValidationError as SchemaValidationError
from pydantic import ValidationError

from src.contracts.knowledge import KnowledgeRequest, KnowledgeResult
from src.contracts.scenario_authoring import ScenarioAuthoring

ROOT = Path(__file__).resolve().parents[1]


def handoff_schemas() -> dict[str, dict]:
    schemas = {}
    for name, model in (
        ("scenario_authoring", ScenarioAuthoring),
        ("knowledge_request", KnowledgeRequest),
        ("knowledge_result", KnowledgeResult),
    ):
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"urn:telesale:{name}:1.0"
        fact = schema.get("$defs", {}).get("FactLabel")
        if fact is not None:
            rules = {
                "budget_vnd": ({"type": "integer", "minimum": 0}, {"const": "VND"}),
                "room_area_m2": ({"type": "number", "exclusiveMinimum": 0}, {"const": "m2"}),
                "has_children": ({"type": "boolean"}, {"type": "null"}),
            }
            fact["allOf"] = [
                {
                    "if": {"properties": {"key": {"const": key}}},
                    "then": {
                        "properties": {"value": v, "unit": u},
                        "required": ["unit"] if key != "has_children" else [],
                    },
                }
                for key, (v, u) in rules.items()
            ] + [
                {
                    "if": {"properties": {"key": {"not": {"enum": list(rules)}}}},
                    "then": {
                        "properties": {
                            "value": {"type": "string", "pattern": r"\S"},
                            "unit": {"type": "null"},
                        }
                    },
                }
            ]
        Draft202012Validator.check_schema(schema)
        schemas[f"{name}.schema.json"] = schema
    return schemas


def policy_chunk_ids() -> set[str]:
    return {
        match
        for path in (ROOT / "policy").glob("*.md")
        for match in re.findall(r"^## \[([^\]]+)\]", path.read_text("utf-8"), re.MULTILINE)
    }


def validate_authoring(path: Path) -> ScenarioAuthoring:
    payload = path.read_text("utf-8-sig")
    schema = handoff_schemas()["scenario_authoring.schema.json"]
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(json.loads(payload))
    value = ScenarioAuthoring.model_validate_json(payload)
    known = policy_chunk_ids()
    for call in value.calls.values():
        for check in call.evaluation.rag_checks:
            if len(set(check.relevant_chunk_ids)) != len(check.relevant_chunk_ids):
                raise ValueError("DUPLICATE_RELEVANT_CHUNK")
            if set(check.relevant_chunk_ids) - known:
                raise ValueError("UNKNOWN_POLICY_CHUNK")
    return value


def validate_collection(values: list[ScenarioAuthoring]) -> None:
    scenarios: set[str] = set()
    dialogues: set[str] = set()
    split_by_group: dict[str, str] = {}
    split_by_customer: dict[str, str] = {}
    for value in values:
        if value.scenario_id in scenarios:
            raise ValueError("DUPLICATE_SCENARIO_ID")
        scenarios.add(value.scenario_id)
        previous = split_by_group.setdefault(value.split_group, value.split)
        if previous != value.split:
            raise ValueError("SPLIT_GROUP_LEAKAGE")
        for call in value.calls.values():
            if call.dialogue_id in dialogues:
                raise ValueError("DUPLICATE_DIALOGUE_ID")
            dialogues.add(call.dialogue_id)
            previous = split_by_customer.setdefault(
                call.evaluation.expected_customer_ref, value.split
            )
            if previous != value.split:
                raise ValueError("CUSTOMER_SPLIT_LEAKAGE")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument("--write-schemas", action="store_true")
    parser.add_argument("--check-schemas", action="store_true")
    args = parser.parse_args()
    for name, schema in handoff_schemas().items():
        content = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        path = ROOT / "schemas" / name
        if args.write_schemas:
            path.write_text(content, "utf-8")
        if args.check_schemas and (not path.exists() or path.read_text("utf-8") != content):
            raise SystemExit(f"SCHEMA_DRIFT: {name}")
    paths = args.paths or [ROOT / "fixtures/scenario_authoring"]
    files = sorted(
        {
            p
            for target in paths
            for p in (list(target.glob("*.json")) if target.is_dir() else [target])
        }
    )
    if not files:
        raise SystemExit("NO_SCENARIO_FILES")
    try:
        values = [validate_authoring(path) for path in files]
        validate_collection(values)
        examples = json.loads(
            (ROOT / "fixtures/knowledge/contract_examples.json").read_text("utf-8")
        )
        for case in examples:
            KnowledgeRequest.model_validate_json(json.dumps(case["request"]))
            KnowledgeResult.model_validate_json(json.dumps(case["result"]))
    except SchemaValidationError as exc:
        location = ".".join(map(str, exc.absolute_path))
        raise SystemExit(f"INVALID_SCHEMA at {location}") from None
    except ValidationError as exc:
        # Preserve diagnostics without echoing script text or local identifiers.
        locations = [".".join(map(str, e["loc"])) for e in exc.errors(include_input=False)]
        raise SystemExit("INVALID_CONTRACT at " + ", ".join(locations)) from None
    except ValueError as exc:
        raise SystemExit(f"INVALID_COLLECTION: {exc}") from None
    print(
        json.dumps(
            {
                "status": "passed",
                "scope": "authoring_validation_and_contract_examples_not_live_pipeline",
                "scenario_count": len(values),
                "call_count": sum(len(v.calls) for v in values),
                "knowledge_example_count": len(examples),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
