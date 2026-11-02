"""Authoring integrity and label/PII boundaries, independent of DB and models."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema import ValidationError as SchemaError
from pydantic import ValidationError

from scripts.validate_scenario_handoff import (
    handoff_schemas,
    validate_authoring,
    validate_collection,
)
from src.contracts.conversation import CandidateFact
from src.contracts.knowledge import KnowledgeRequest, KnowledgeResult
from src.contracts.scenario_authoring import (
    ScenarioAuthoring,
    build_runtime_input,
    to_btc_scenario,
)

ROOT = Path(__file__).resolve().parents[1]
PATHS = sorted((ROOT / "fixtures/scenario_authoring").glob("*.json"))
EXAMPLES = json.loads((ROOT / "fixtures/knowledge/contract_examples.json").read_text("utf-8"))


def example() -> dict:
    return json.loads(PATHS[0].read_text("utf-8"))


def parse(value: dict) -> ScenarioAuthoring:
    return ScenarioAuthoring.model_validate_json(json.dumps(value))


def test_all_authoring_and_knowledge_examples_and_schema_drift():
    schemas = handoff_schemas()
    for name, schema in schemas.items():
        assert json.loads((ROOT / "schemas" / name).read_text("utf-8")) == schema
    values = [validate_authoring(p) for p in PATHS]
    validate_collection(values)
    assert len(values) == 3 and sum(len(v.calls) for v in values) == 6
    for case in EXAMPLES:
        for name, model, payload in (
            ("knowledge_request", KnowledgeRequest, case["request"]),
            ("knowledge_result", KnowledgeResult, case["result"]),
        ):
            Draft202012Validator(
                schemas[name + ".schema.json"], format_checker=FormatChecker()
            ).validate(payload)
            model.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    "path,value",
    [
        (["customer_phone"], 901234567),
        (["calls", "call_1", "incoming_identity"], {}),
        (["calls", "call_1", "call_date"], "2026-02-30"),
        (["calls", "call_1", "customer_id"], "ORACLE-CUSTOMER"),
        (["calls", "call_1", "turns", 1, "idx"], 1),
        (["calls", "call_1", "annotations", "facts", 0, "source_turn_idx"], 1),
        (["calls", "call_1", "annotations", "facts", 0, "source_turn_idx"], 99),
        (["calls", "call_1", "annotations", "facts", 1, "value"], "5tr"),
        (["calls", "call_1", "annotations", "facts", 1, "unit"], "USD"),
        (["calls", "call_1", "annotations", "facts", 1, "key"], "quantity"),
        (["calls", "call_2", "annotations", "requirements", 1, "quantity"], 0),
        (["calls", "call_2", "annotations", "requirements", 5, "condition"], None),
        (["calls", "call_1", "input_mode"], "asr_transcript"),
        (["calls", "call_2", "input_mode"], "asr_transcript"),
        (["calls", "call_1", "speaker_profiles"], {}),
        (["calls", "call_1", "audio", "relative_path"], "../outside.wav"),
        (["calls", "call_1", "audio", "qc_status"], "passed"),
        (["calls", "call_1", "audio", "status"], "available"),
        (["calls", "call_1", "audio", "wer"], 0.0),
    ],
)
def test_invalid_script_contracts_are_rejected(path, value):
    data = example()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValidationError):
        parse(data)


def test_json_schema_rejects_budget_string_without_python_after_validator():
    data = example()
    data["calls"]["call_1"]["annotations"]["facts"][1]["value"] = "5tr"
    with pytest.raises(SchemaError):
        Draft202012Validator(handoff_schemas()["scenario_authoring.schema.json"]).validate(data)


def test_runtime_receives_only_customer_inputs_not_gold_or_future_agent_script():
    for path in PATHS:
        data = json.loads(path.read_text("utf-8"))
        for call in data["calls"].values():
            call["evaluation"]["expected_customer_ref"] = "ORACLE-IDENTITY"
            call["evaluation"]["ground_truth_facts"] = {"sentinel": "ORACLE-ANSWER"}
            call["evaluation"]["success_if"] = {"agent_must_say": "ORACLE-SUCCESS"}
            for turn in call["turns"]:
                if turn["speaker"] == "A":
                    turn["text"] = "FUTURE-AGENT-SCRIPT"
        value = parse(data)
        for key in value.calls:
            envelope = build_runtime_input(value, key)
            serialized = json.dumps(envelope)
            assert not any(
                s in serialized
                for s in (
                    "ORACLE-",
                    "FUTURE-AGENT",
                    "annotations",
                    "evaluation",
                    "rag_checks",
                    "expected_need_ref",
                    "must_not_ask",
                    "memory_expectation",
                    "external_events",
                )
            )
            assert set(envelope["runtime"]) == {
                "scenario_id",
                "call",
                "channel",
                "call_date",
                "input_mode",
                "customer_turns",
            }
            assert "customer_id" not in envelope["local_identity"]


def test_asr_input_alignment_and_business_date_preserved():
    data = example()
    call = data["calls"]["call_1"]
    call["input_mode"] = "asr_transcript"
    call["customer_turns_asr"] = ["năm chịu", "để hỏi chồn"]
    value = parse(data)
    runtime = build_runtime_input(value, "call_1")["runtime"]
    assert runtime["customer_turns"] == call["customer_turns_asr"]
    assert runtime["call_date"] == "2026-10-21"
    call["customer_turns_asr"].pop()
    with pytest.raises(ValidationError, match="ASR_CUSTOMER_TURN_ALIGNMENT"):
        parse(data)


def test_old_order_policy_case_is_kept_as_evaluator_label_not_runtime_context():
    value = validate_authoring(PATHS[2])
    check = value.calls["call_1"].evaluation.rag_checks[0]
    assert check.expected_policy_version == "2026-06"
    assert set(check.relevant_chunk_ids) == {"CL-01", "DT-OLD-01"}
    runtime = build_runtime_input(value, "call_1")
    assert "2026-06" not in json.dumps(runtime)
    assert "28/09/2026" in runtime["runtime"]["customer_turns"][0]


def test_unknown_policy_reference_fails_local_validator(tmp_path):
    data = json.loads(PATHS[2].read_text("utf-8"))
    data["calls"]["call_1"]["evaluation"]["rag_checks"][0]["relevant_chunk_ids"] = ["NOPE"]
    target = tmp_path / "scenario.json"
    target.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ValueError, match="UNKNOWN_POLICY_CHUNK"):
        validate_authoring(target)


def test_split_and_identifier_integrity_across_files():
    data = example()
    first = parse(data)
    with pytest.raises(ValueError, match="DUPLICATE_SCENARIO_ID"):
        validate_collection([first, first])
    second = copy.deepcopy(data)
    second["scenario_id"] = "SC-OTHER"
    second["split"] = "test"
    for call in second["calls"].values():
        call["dialogue_id"] += "-OTHER"
    with pytest.raises(ValueError, match="SPLIT_GROUP_LEAKAGE"):
        validate_collection([first, parse(second)])
    second["split_group"] = "OTHER-GROUP"
    with pytest.raises(ValueError, match="CUSTOMER_SPLIT_LEAKAGE"):
        validate_collection([first, parse(second)])


def test_same_phone_is_not_counted_as_same_customer_and_runtime_does_not_choose():
    value = validate_authoring(PATHS[1])
    refs = {c.evaluation.expected_customer_ref for c in value.calls.values()}
    assert refs == {"C034", "C035"}
    envelopes = [build_runtime_input(value, key) for key in value.calls]
    assert envelopes[0]["local_identity"] == envelopes[1]["local_identity"]
    assert all("C034" not in json.dumps(e) and "C035" not in json.dumps(e) for e in envelopes)


def test_btc_projection_uses_customer_script_only_and_no_requested_action_success():
    value = parse(example())
    exported = to_btc_scenario(value)
    assert exported["calls"]["call_2"]["success_if"]["must_not_call_tools"] == ["order.create"]
    assert len(exported["calls"]["call_1"]["customer_turns"]) == 2
    assert "annotations" not in exported["calls"]["call_1"]
    assert "expected_customer_ref" not in exported["calls"]["call_1"]


def test_extensions_do_not_silently_expand_memory_v1():
    value = parse(example())
    deadline = value.calls["call_2"].annotations.requirements[4]
    assert deadline.kind == "delivery" and deadline.exact_at is None
    with pytest.raises(ValidationError):
        CandidateFact.model_validate_json(
            json.dumps(
                {
                    "key": "quantity",
                    "value": 1,
                    "confidence": 0.99,
                    "source": {"kind": "customer", "session_id": "S", "turn_id": "T"},
                }
            )
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("query_redacted", "Số điện thoại tôi là 0901234567"),
        ("expected_answer", "ORACLE"),
        ("top_k", 0),
        ("order_created_on", "2026-10-20"),
    ],
)
def test_invalid_or_unredacted_knowledge_request(field, value):
    request = copy.deepcopy(EXAMPLES[0]["request"])
    request[field] = value
    with pytest.raises(ValidationError):
        KnowledgeRequest.model_validate_json(json.dumps(request))


@pytest.mark.parametrize(
    "cid",
    [
        "NB-01",
        "NB-03",
        "NB-04",
        "NB-02",
        "KM-06",
        "NB-01#SKU",
        "NB-03#company",
        "NB-04#metric",
        "NB-02#date",
        "KM-06#floor",
    ],
)
def test_raw_internal_or_mixed_chunks_cannot_be_forwarded_as_public_evidence(cid):
    result = copy.deepcopy(EXAMPLES[0]["result"])
    result["retrieved_chunk_ids"] = [cid]
    result["safe_evidence"][0]["chunk_id"] = cid
    with pytest.raises(ValidationError):
        KnowledgeResult.model_validate_json(json.dumps(result))


def test_knowledge_denial_and_safe_projection_model_boundary():
    denied = KnowledgeResult.model_validate_json(json.dumps(EXAMPLES[1]["result"]))
    assert denied.decision == "abstain"
    assert denied.retrieved_chunk_ids == ["NB-01"]
    assert "NB-01" not in json.dumps(denied.model_view())
    restock = KnowledgeResult.model_validate_json(json.dumps(EXAMPLES[2]["result"]))
    assert restock.safe_evidence[0].disclosure == "restock_projection"
    assert restock.safe_evidence[0].projection_ref
    assert "200" not in restock.safe_evidence[0].text
    result = copy.deepcopy(EXAMPLES[0]["result"])
    result["safe_evidence"] = []
    with pytest.raises(ValidationError, match="ANSWERABLE_REQUIRES_EVIDENCE"):
        KnowledgeResult.model_validate_json(json.dumps(result))
