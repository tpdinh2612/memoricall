"""Provenance/semantic input boundaries and real DB acceptance for the fixture runner."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.run_mem003_sanity import DATASET_FIXTURE, FIXTURE, run
from src.contracts.conversation import CandidateFact, StructuredConversation
from src.contracts.events import AgentAdvice
from src.memory.models import Fact

DATA = json.loads(FIXTURE.read_text("utf-8"))
SOURCE = json.loads((FIXTURE.parent / "source_dialogues.json").read_text("utf-8"))
BY_ID = {x["id"]: x for x in SOURCE["dialogues"]}
DATASET = json.loads(DATASET_FIXTURE.read_text("utf-8"))
CATALOG = json.loads((FIXTURE.parent / "scenario_catalog.json").read_text("utf-8"))


@pytest.mark.parametrize("case", DATA["cases"], ids=lambda c: c["id"])
def test_mock_inputs_have_explicit_provenance_and_valid_candidates(case):
    for session in case["sessions"]:
        for obs in session["observations"]:
            ref = obs["source_ref"]
            if ref.startswith("D"):
                dialogue, turn = ref.split("#")
                original = BY_ID[dialogue]["turns"][int(turn) - 1]
                assert original["text"] == obs["text"]
                assert original["speaker"] == "C"
                assert original["idx"] == obs["turn_index"]
            else:
                assert ref == "team-authored" and "supplement" in case["origin"]
            for candidate in obs["candidate_facts"]:
                payload = dict(
                    candidate, source={"kind": "customer", "session_id": "S", "turn_id": "T"}
                )
                CandidateFact.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("key,value", [("budget_vnd", "6tr"), ("size", 43), ("quantity", 3)])
def test_invalid_nlp_does_not_cross_contract_boundary(key, value):
    payload = {
        "key": key,
        "value": value,
        "confidence": 0.97,
        "unit": "VND" if key == "budget_vnd" else None,
        "source": {"kind": "customer", "session_id": "S", "turn_id": "T"},
    }
    with pytest.raises(ValidationError):
        CandidateFact.model_validate_json(json.dumps(payload))


@pytest.mark.postgres
def test_real_memory_replay_all_cases_and_isolation(dsn, tmp_path: Path):
    report = run(dsn)
    assert report["status"] == "passed"
    assert report["case_count"] == 10
    assert report["check_count"] >= 64
    assert len({c["namespace_id"] for c in report["cases"]}) == 10
    # Reports must be serializable without leaking local identity lookup values.
    encoded = json.dumps(report)
    assert "customer_phone" not in encoded and "postgresql://" not in encoded
    target = tmp_path / "sanity.json"
    target.write_text(encoded, "utf-8")
    assert json.loads(target.read_text("utf-8"))["status"] == "passed"


def test_catalog_accounts_for_every_source_turn_without_hiding_gaps():
    assert len(BY_ID) == 40
    assert len(DATASET["cases"]) == len(CATALOG["scenarios"]) == 20
    expected_refs = {f"{d['id']}#{t['idx']}" for d in SOURCE["dialogues"] for t in d["turns"]}
    records = [t for c in CATALOG["scenarios"] for t in c["turn_disposition"]]
    assert len(records) == len(expected_refs) == 322
    assert {r["source_ref"] for r in records} == expected_refs
    assert sum(r["role"] == "observation" for r in records) == 161
    for case, catalog in zip(DATASET["cases"], CATALOG["scenarios"], strict=True):
        assert case["id"] == catalog["scenario_id"]
        assert case["remaining_requirements"] == catalog["remaining_requirements"]
        assert case["remaining_requirements"]  # replay must not masquerade as feature acceptance
        assert case["feature_status"] != "complete"


@pytest.mark.parametrize("case", DATASET["cases"], ids=lambda c: c["id"])
def test_full_dataset_observations_and_quotes_match_source_roles(case):
    for session in case["sessions"]:
        source = BY_ID[session["dialogue_id"]]
        assert [o["turn_index"] for o in session["observations"]] == [
            t["idx"] for t in source["turns"] if t["speaker"] == "C"
        ]
        for obs in session["observations"]:
            original = source["turns"][obs["turn_index"] - 1]
            assert obs["source_ref"] == f"{source['id']}#{original['idx']}"
            if obs["text_transform"] == "none":
                assert original["text"] == obs["text"]
            else:
                assert obs["text_transform"] == "fixture_pii_redaction"
                assert "[" in obs["text"]
            for fact in obs["candidate_facts"]:
                CandidateFact.model_validate_json(
                    json.dumps(
                        dict(fact, source={"kind": "customer", "session_id": "S", "turn_id": "T"})
                    )
                )
        for quote in session["advice"]:
            original = source["turns"][quote["turn_index"] - 1]
            assert original["speaker"] == "A"
            for item in quote["items"]:
                assert item["sku"] == original["entities"]["sku"]
                if item["price_vnd"] is not None:
                    assert item["price_vnd"] == original["entities"]["price_vnd"]


@pytest.mark.postgres
def test_dataset_replay_coverage_with_real_postgresql(dsn):
    report = run(dsn, DATASET_FIXTURE)
    assert report["status"] == "passed"
    assert report["case_count"] == 20 and report["dialogue_count"] == 40
    assert report["customer_observation_count"] == 161
    assert report["feature_acceptance"] == "not_full_scenario_acceptance"
    assert all(c["remaining_requirements"] for c in report["cases"])
    assert len({c["namespace_id"] for c in report["cases"]}) == 20


def test_team_handoff_examples_match_runtime_models_and_keep_drafts_separate():
    handoff = json.loads((FIXTURE.parent / "memory_contract_examples.json").read_text("utf-8"))
    assert handoff["status"] == "proposed_for_team_review"
    assert handoff["usage_rules"]["extensions_not_accepted_by_v1"]
    for conversation in handoff["runtime_contract_v1_examples"]:
        StructuredConversation.model_validate_json(json.dumps(conversation))
    for item in handoff["candidate_fact_v1_examples"]:
        CandidateFact.model_validate_json(json.dumps(item["payload"]))
    AgentAdvice.model_validate_json(json.dumps(handoff["historical_advice_v1_example"]))
    for fact in handoff["expected_memory_projection_example"]["facts"]:
        Fact.model_validate_json(json.dumps(fact))
