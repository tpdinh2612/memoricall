from __future__ import annotations

from datetime import date

from eval import mock_tools
from eval.annotate_trace import annotate_row
from src.tools.eval_business_adapter import EvaluationBusinessAdapter


def test_historical_quote_and_variant_eligibility_match_reference() -> None:
    adapter = EvaluationBusinessAdapter("0990000000", date(2026, 10, 21))
    expected = mock_tools.pricing_get_quote("SKU-SN-RUN1-38-DEN", on="2026-10-21",
                                            customer_phone="0990000000")
    actual = adapter.execute("pricing_get_quote", {"sku": "SKU-SN-RUN1-38-DEN", "qty": 1})
    assert actual["final_price_vnd"] == expected["final_price_vnd"]
    assert actual["applied_promos"] == expected["applied_promos"]
    assert "_internal_price_floor_vnd" not in actual

    excluded = EvaluationBusinessAdapter("0990000000", date(2026, 10, 22)).execute(
        "pricing_get_quote", {"sku": "SKU-SN-RUN1-43-DEN", "qty": 1})
    ref = mock_tools.pricing_get_quote("SKU-SN-RUN1-43-DEN", on="2026-10-22",
                                       customer_phone="0990000000")
    assert excluded["final_price_vnd"] == ref["final_price_vnd"]
    assert excluded["ineligible_promos"] == ref["ineligible_promos"]


def test_inventory_date_and_promo_quote_order_match_reference() -> None:
    adapter = EvaluationBusinessAdapter("0990000000", date(2026, 11, 11))
    lines = [{"sku": "SKU-XM-4P", "qty": 1}]
    expected = mock_tools.pricing_quote_order(lines, on="2026-11-11",
                                              customer_phone="0990000000")
    actual = adapter.execute("pricing_quote_order", {"lines": lines})
    assert actual == expected
    expected_stock = mock_tools.inventory_check("SKU-XM-4P", "2026-11-11")
    actual_stock = adapter.execute("inventory_check", {"sku": "SKU-XM-4P"})
    assert {key: actual_stock[key] for key in expected_stock} == expected_stock


def test_order_create_status_and_customer_ownership_are_isolated(monkeypatch) -> None:
    monkeypatch.setattr(mock_tools, "_ORDERS", {})
    monkeypatch.setattr(mock_tools, "_ONCE_USED", set())
    customer = next(item for item in mock_tools.CRM if item.get("phone"))
    phone = customer["phone"]
    sku = "SKU-MB-MON"
    quote = mock_tools.pricing_get_quote(sku, on="2026-10-21", customer_phone=phone)
    owner = EvaluationBusinessAdapter(phone, date(2026, 10, 21))
    created = owner.execute("order_create", {
        "sku": sku, "qty": 1, "price_vnd": quote["final_price_vnd"],
        "payment": "COD", "address": "Hồ Chí Minh",
    })
    assert created["status"] == "created"
    assert created["total_vnd"] == quote["final_price_vnd"]
    assert owner.execute("order_status", {"order_id": created["order_id"]})["orders"]

    other = EvaluationBusinessAdapter("0990000000", date(2026, 10, 21))
    assert other.execute("order_status", {"order_id": created["order_id"]}) == {"orders": []}


def test_annotation_draft_uses_observed_text_and_leaves_unknown_null() -> None:
    row = annotate_row({"run_id": "r", "config": "full", "scenario_id": "s",
                        "call": "call_1", "turn": 1,
                        "agent_text": "SKU-X có giá 1.234.000đ, địa chỉ nhận hàng là gì?"})
    assert row["claims"][0]["sku"] == "SKU-X"
    assert row["questions"][0]["slot"] == "delivery_address"
    assert row["facts_used"] is None
    assert row["annotation_reviewed_by"] is None
    assert "ground_truth" not in row
