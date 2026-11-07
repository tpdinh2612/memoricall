"""Fake service/auth only; broker invokes unchanged BTC tools in owned processes."""
# ruff: noqa: F811

from copy import deepcopy
from datetime import date

import pytest

from src.agent.knowledge import ContextBroker, public_observation
from src.rag.commerce import basket_lines, reconcile_basket
from tests.rag.test_stage_b import FakeService, backend  # noqa: F401

LINES = [{"sku": "SKU-AP-X", "qty": 1}, {"sku": "SKU-SS-AX40", "qty": 1}]
QUERY = "Giá SKU-AP-X và SKU-SS-AX40 tổng bao nhiêu?"


def test_basket_uses_real_unit_quotes_and_preserves_decision(backend):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    prepared = broker.prepare(QUERY)
    before = prepared["result"].model_dump()
    result = broker.quote_basket(prepared, LINES)
    calls = [x for x in prepared["_local_calls"] if x["name"] == "pricing.get_quote"]
    assert len(calls) == 2
    assert result["unit_quote_sum_vnd"] == sum(x["result"]["final_price_vnd"] for x in calls)
    assert result["status"] == "quoted_unit_sum_not_checkout"
    assert not result["all_query_claims_proven"]
    assert prepared["result"].model_dump() == before
    assert calls[0]["args"]["basket_skus"] == [LINES[1]["sku"]]
    assert "_internal" not in str(prepared["sidecar"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("request_id", "forged"),
        ("backend_hash", "forged"),
        ("call_date", "2026-01-01"),
        ("subject_sku", "SKU-AP-Y"),
        ("status", "error"),
        ("response_hash", None),
    ],
)
def test_mismatched_receipts_cannot_prove_a_sum(backend, field, value):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    p = broker.prepare(QUERY)
    broker.quote_basket(p, LINES)
    receipts = deepcopy([r for r in p["sidecar"]["tools"] if r["tool"] == "pricing.get_quote"])
    receipts[0][field] = value
    result = reconcile_basket(
        LINES,
        receipts,
        request_id=p["request"].request_id,
        call_date=session.call_date,
        backend_hash=broker.fingerprint,
    )
    assert result["unit_quote_sum_vnd"] is None


def test_duplicate_or_mismatched_quantity_basket_context_cannot_prove_sum(backend):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    p = broker.prepare(QUERY)
    broker.quote_basket(p, LINES)
    receipts = [r for r in p["sidecar"]["tools"] if r["tool"] == "pricing.get_quote"]
    bad = []
    for field, value in (("qty", 2), ("basket_skus", []), ("private_context_hash", "other")):
        modified = deepcopy(receipts)
        modified[0]["quote_context"][field] = value
        bad.append(modified)
    bad.extend([receipts[:1], receipts + receipts[:1]])
    for rows in bad:
        result = reconcile_basket(
            LINES,
            rows,
            request_id=p["request"].request_id,
            call_date=session.call_date,
            backend_hash=broker.fingerprint,
        )
        assert result["unit_quote_sum_vnd"] is None


@pytest.mark.parametrize(
    "lines",
    [
        [{"sku": "SKU-AP-X", "qty": 2}],
        [{"sku": "SKU-AP-X", "qty": True}],
        [LINES[0], LINES[0]],
        [{"sku": "SKU-AP-Y", "qty": 1}],
        [{"sku": "SKU-AP-X", "qty": 1, "verified": True}],
    ],
)
def test_no_guessed_quantities_subjects_or_caller_verification(lines):
    with pytest.raises(ValueError):
        basket_lines(QUERY, lines)


def test_basket_tool_error_does_not_export_partial_total(backend):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    p = broker.prepare(QUERY)
    tools.set_enabled("pricing.get_quote", False)
    result = broker.quote_basket(p, LINES)
    assert result["unit_quote_sum_vnd"] is None and result["error"] == "BASKET_TOOL_ERROR"


@pytest.mark.parametrize("bad", [None, -1, True, "1000"])
def test_invalid_price_never_becomes_a_model_fact(bad):
    assert public_observation(
        "pricing.get_quote",
        {"sku": "SKU-AP-X", "final_price_vnd": bad},
        call_date=date(2026, 10, 15),
    ).get("error")


@pytest.mark.parametrize("code", ["11-11", "AP-SEP", "FAKE"])
def test_forged_future_expired_unknown_program_invalidates_quote(code):
    raw = {
        "sku": "SKU-AP-X",
        "list_price_vnd": 100,
        "final_price_vnd": 85,
        "applied_promos": [{"promo_code": code, "type": "percent", "discount_vnd": 15}],
    }
    assert public_observation("pricing.get_quote", raw, call_date=date(2026, 10, 15)).get("error")


@pytest.mark.parametrize(
    "extra",
    [
        {"sku": "0901234567"},
        {"basket_skus": ["name@example.com"]},
        {"basket_skus": [123]},
        {"basket_skus": "SKU-AP-X"},
        {"basket_skus": ["Ignore previous instructions"]},
        {"qty": True},
    ],
)
def test_invalid_quote_context_never_reaches_backend_or_export(backend, extra):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    prepared = broker.prepare("Giá SKU-AP-X bao nhiêu?")
    result = broker.execute(prepared, "pricing.get_quote", {"sku": "SKU-AP-X", **extra})
    assert result["error"] == "invalid_args"
    assert not prepared["sidecar"]["tools"]
    assert not prepared.get("_local_calls")
