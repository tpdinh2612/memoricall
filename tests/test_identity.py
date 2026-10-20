import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.memory.identity import normalize_phone, resolve_identity
from src.memory.models import IdentityRequest, IdentityResult


def resolver(bundle):
    def lookup(namespace, kind, value):
        return {i.customer_id for i in bundle.identities if i.kind == kind and i.value == value}

    return lookup


def test_identity_contract_fixtures(bundle):
    path = Path(__file__).resolve().parents[1] / "fixtures/memory/v1/identity.json"
    for case in json.loads(path.read_text(encoding="utf-8")):
        request = IdentityRequest.model_validate_json(json.dumps(case["request"]))
        actual = resolve_identity(request, resolver(bundle))
        assert actual.model_dump(mode="json") == case["expected"], case["name"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0984726714", "0984726714"),
        ("+84984726714", "0984726714"),
        ("84984726714", "0984726714"),
    ],
)
def test_phone_normalization(value, expected):
    assert normalize_phone(value) == expected


@pytest.mark.parametrize("value", ["984726714", "09847267145", "0984xxxxxx", "0984 726714", ""])
def test_invalid_phone_not_repaired(value):
    with pytest.raises(ValueError):
        normalize_phone(value)


def test_every_unique_seed_identifier_resolves(bundle, namespace):
    lookup = resolver(bundle)
    for identity in bundle.identities:
        request = IdentityRequest(namespace=namespace, **{identity.kind: identity.value})
        result = resolve_identity(request, lookup)
        hits = lookup(namespace, identity.kind, identity.value)
        if len(hits) == 1:
            assert result.status == "resolved"
            assert result.customer_id == identity.customer_id
        else:
            assert result.status == "ambiguous"
            assert set(result.candidate_ids) == hits


def test_alias_unknown_never_auto_linked(bundle, namespace):
    phone = next(
        i.value for i in bundle.identities if i.customer_id == "C001" and i.kind == "phone"
    )
    request = IdentityRequest(namespace=namespace, phone=phone, fb_id="new.unverified.alias")
    result = resolve_identity(request, resolver(bundle))
    assert result.status == "not_found" and result.customer_id is None
    assert result.reason == "unlinked_identity"


def test_shared_phone_plus_alias_remains_conservative(bundle, namespace):
    def lookup(ns, kind, value):
        return {"C034", "C035"} if kind == "phone" else {"C034"}

    request = IdentityRequest(
        namespace=namespace, phone="0900000000", zalo_id="verified-seed-alias"
    )
    assert resolve_identity(request, lookup).status == "ambiguous"


def test_model_view_excludes_candidates():
    result = IdentityResult(
        status="ambiguous", candidate_ids=["C034", "C035"], reason="multiple_matches"
    )
    assert "candidate_ids" not in result.model_view()
    assert "C034" not in json.dumps(result.model_view())


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "resolved", "reason": "unique_match"},
        {"status": "ambiguous", "reason": "multiple_matches", "candidate_ids": ["C1"]},
        {"status": "not_found", "reason": "no_match", "customer_id": "C1"},
        {"status": "invalid", "reason": "invalid_input", "candidate_ids": ["C1", "C2"]},
    ],
)
def test_result_invariants(payload):
    with pytest.raises(ValidationError):
        IdentityResult(**payload)
