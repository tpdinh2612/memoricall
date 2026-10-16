import hashlib
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from scripts.generate_schemas import contracts
from src.memory.models import CustomerSource, Fact, MemoryRecord, Namespace, SeedSource, Session
from src.memory.seed_adapter import load_seed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fact():
    return Fact(
        fact_id="F1",
        customer_id="C001",
        scope_id="need:N1",
        key="budget_vnd",
        value=5000000,
        status="active",
        observed_at=datetime(2026, 10, 15, tzinfo=UTC),
        valid_from=datetime(2026, 10, 15, tzinfo=UTC),
        source=CustomerSource(session_id="S1", turn_id="T1"),
    )


def test_btc_sources_unchanged():
    manifest = json.loads((ROOT / "data/btc/SOURCE_MANIFEST.json").read_text(encoding="utf-8"))
    for name, digest in manifest["sha256"].items():
        assert hashlib.sha256((ROOT / "data/btc" / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("name", list(contracts()))
def test_exported_schema_is_valid_and_current(name):
    actual = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(actual)
    assert actual == contracts()[name]


def test_contract_fixtures():
    cases = json.loads((ROOT / "fixtures/memory/v1/records.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(
        contracts()["memory_record.schema.json"], format_checker=FormatChecker()
    )
    for case in cases:
        if case["valid"]:
            validator.validate(case["payload"])
            MemoryRecord.model_validate_json(json.dumps(case["payload"]))
        else:
            assert list(validator.iter_errors(case["payload"])), case["name"]
            with pytest.raises(ValidationError):
                MemoryRecord.model_validate_json(json.dumps(case["payload"]))


def test_identity_fixtures_match_json_schemas():
    cases = json.loads((ROOT / "fixtures/memory/v1/identity.json").read_text(encoding="utf-8"))
    schemas = contracts()
    for case in cases:
        for field, filename in [("request", "identity_request"), ("expected", "identity_result")]:
            Draft202012Validator(
                schemas[f"{filename}.schema.json"], format_checker=FormatChecker()
            ).validate(case[field])


@pytest.mark.parametrize(
    ("key", "value", "scope"),
    [
        ("budget_vnd", -1, "need:N1"),
        ("budget_vnd", 5.5, "need:N1"),
        ("budget_vnd", True, "need:N1"),
        ("budget_vnd", "5tr", "need:N1"),
        ("room_area_m2", 0, "need:N1"),
        ("room_area_m2", True, "need:N1"),
        ("has_children", 1, "customer"),
        ("size", 39, "need:N1"),
        ("color", " ", "need:N1"),
        ("budget_vnd", 5000000, "customer"),
        ("unknown_key", "x", "customer"),
        ("order_id", "OD1", "order:OD1"),
    ],
)
def test_invalid_fact_semantics(fact, key, value, scope):
    payload = fact.model_dump()
    payload.update(key=key, value=value, scope_id=scope)
    with pytest.raises(ValidationError):
        Fact.model_validate(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("status", "made_up"),
        ("schema_version", "0.1"),
        ("observed_at", datetime(2026, 10, 15)),
        ("valid_to", datetime(2026, 1, 1, tzinfo=UTC)),
        ("supersedes", "F1"),
    ],
)
def test_invalid_fact_metadata(fact, field, value):
    payload = fact.model_dump()
    payload[field] = value
    with pytest.raises(ValidationError):
        Fact.model_validate(payload)


def test_seed_source_does_not_invent_turn():
    source = SeedSource(file="crm_seed.json", record_ref="customers/C001", sha256="a" * 64)
    assert "turn_id" not in source.model_dump()
    with pytest.raises(ValidationError):
        CustomerSource(session_id="S1")


def test_seed_preserves_counts_history_and_precision(bundle, raw_seed):
    assert bundle.counts() == {"customers": 50, "identities": 92, "sessions": 3, "facts": 0}
    assert {c.customer_id for c in bundle.customers} == {
        c["customer_id"] for c in raw_seed["customers"]
    }
    assert all(s.started_at is None and s.ended_at is None for s in bundle.sessions)
    for original in raw_seed["customers"]:
        for old in original.get("sessions", []):
            actual = next(s for s in bundle.sessions if s.session_id == old["session_id"])
            assert actual.summary == old["summary"]
            assert actual.call_date.isoformat() == old["date"]
            assert actual.customer_id == original["customer_id"]


@pytest.mark.parametrize(
    "change",
    [
        "duplicate_customer",
        "duplicate_session",
        "wrong_phone",
        "unknown_field",
        "bad_date",
        "missing_name",
    ],
)
def test_reject_invalid_seed(tmp_path, raw_seed, change):
    data = json.loads(json.dumps(raw_seed))
    if change == "duplicate_customer":
        data["customers"].append(data["customers"][0])
    elif change == "duplicate_session":
        old = next(c for c in data["customers"] if c.get("sessions"))["sessions"][0]
        data["customers"][0]["sessions"] = [old, old]
    elif change == "wrong_phone":
        data["customers"][0]["phone"] = 123
    elif change == "unknown_field":
        data["customers"][0]["ground_truth_facts"] = {"budget_vnd": 9000000}
    elif change == "bad_date":
        next(c for c in data["customers"] if c.get("sessions"))["sessions"][0]["date"] = "bad"
    else:
        del data["customers"][0]["name"]
    path = tmp_path / "seed.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises((ValueError, ValidationError)):
        load_seed(path)


def test_namespace_has_no_delimiter_collision():
    a = Namespace(run_id="a:b", config="full", scenario_id="c")
    b = Namespace(run_id="a", config="full", scenario_id="b:c")
    assert a.namespace_id != b.namespace_id


def test_session_rejects_naive_and_reversed_times(bundle):
    data = bundle.sessions[0].model_dump()
    data["started_at"] = datetime(2026, 2, 17)
    with pytest.raises(ValidationError):
        Session.model_validate(data)


def test_btc_callbrief_required_contract_preserved():
    schema = json.loads(
        (ROOT / "data/btc/schemas/call_brief.schema.json").read_text(encoding="utf-8")
    )
    assert set(schema["required"]) == {
        "customer_phone",
        "is_returning",
        "n_previous_sessions",
        "last_session",
        "products_advised",
        "open_blockers",
        "must_not_ask",
        "suggested_opening",
        "generated_at",
        "latency_ms",
    }
    Draft202012Validator.check_schema(schema)


def test_raw_btc_crm_still_returns_ambiguous(raw_seed):
    path = ROOT / "data/btc/eval/mock_tools.py"
    spec = importlib.util.spec_from_file_location("btc_mock", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    phone = next(c["phone"] for c in raw_seed["customers"] if c["customer_id"] == "C034")
    result = module.crm_get_customer(phone=phone)
    assert result["ambiguous"] is True
    assert {c["customer_id"] for c in result["candidates"]} == {"C034", "C035"}
