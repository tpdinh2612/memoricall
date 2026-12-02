from __future__ import annotations

from eval import reference_eval, run_eval


def _scenario(expected: dict, *, also_ordered=None, total=1500) -> dict:
    return {"scenario_id": "S", "calls": {"call_1": {
        "success_if": {"tool_called": "order.create", "args_match": expected,
                       "also_ordered": also_ordered, "total_match_vnd": total},
    }}}


def _trace(args: dict) -> dict:
    return {("S", "call_1"): [{"turn": 1, "agent_text": "Đã tạo đơn.",
                                 "tool_calls": [{"name": "order.create", "args": args,
                                                 "result": {"status": "created"}}]}]}


def test_order_args_also_ordered_and_total_assertions_positive_and_negative() -> None:
    expected = {"sku": "SKU-A", "qty": 1, "price_vnd": 1000,
                "payment": "COD", "address": "Synthetic street 1",
                "customer_phone": "0900000001"}
    args = {"lines": [{"sku": "SKU-A", "qty": 1, "price_vnd": 1000},
                      {"sku": "SKU-B", "qty": 1, "price_vnd": 500}],
            "payment": "COD", "address": "Synthetic street 1",
            "customer_phone": "0900000001"}
    scenario = {"S": _scenario(expected, also_ordered=["SKU-B"], total=1500)}
    assert reference_eval.task_success_rate(scenario, _trace(args))["value"] == 100.0

    wrong_address = {**args, "address": "Synthetic street 2"}
    assert reference_eval.task_success_rate(scenario, _trace(wrong_address))["value"] == 0.0
    missing_line = {**args, "lines": args["lines"][:1]}
    assert reference_eval.task_success_rate(scenario, _trace(missing_line))["value"] == 0.0
    wrong_total = {**args, "lines": [*args["lines"],
                                      {"sku": "SKU-C", "qty": 1, "price_vnd": 100}]}
    assert reference_eval.task_success_rate(scenario, _trace(wrong_total))["value"] == 0.0


def test_public_trace_redacts_exact_identity_and_address_assertions() -> None:
    row = run_eval._trace({
        "config": "full", "customer_text": "Alo", "agent_text": "Đã tạo đơn.",
        "tool_calls": [{"name": "order_create", "args": {
            "customer_phone": "0900000001", "address": "Synthetic street 1",
            "sku": "SKU-A", "qty": 1, "price_vnd": 1000, "payment": "COD",
        }, "result": {"status": "created"}}], "metrics": {"chat_total_latency_ms": 20},
    }, run_id="r", scenario_id="S", call="call_1", turn=1, brief_ms=2)
    args = row["tool_calls"][0]["args"]
    assert args["customer_phone"] == "[REDACTED]"
    assert args["address"] == "[REDACTED]"
    # Exact-match scoring must fail closed on the redacted public trace.
    scenario = {"S": _scenario({"customer_phone": "0900000001",
                                "address": "Synthetic street 1", "sku": "SKU-A",
                                "qty": 1, "price_vnd": 1000, "payment": "COD"})}
    assert reference_eval.task_success_rate(scenario, {("S", "call_1"): [row]})[
        "value"] == 0.0
