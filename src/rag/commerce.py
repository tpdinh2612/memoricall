"""Typed commerce facts from linked tool receipts, never pricing formulas.

This local sidecar is not a KnowledgeResult decision or a provider payload.
The host supplies a proposed basket; catalog membership is not order ownership.
"""

import re

from src.rag.config import digest

SKU = r"SKU-[A-Z0-9]+(?:-[A-Z0-9]+)*"


def basket_lines(query, lines):
    if not isinstance(lines, list) or not 1 <= len(lines) <= 2:
        raise ValueError("BASKET_SCOPE_UNSUPPORTED")
    if any(
        not isinstance(x, dict)
        or set(x) != {"sku", "qty"}
        or not isinstance(x["sku"], str)
        or not re.fullmatch(SKU, x["sku"])
        or type(x["qty"]) is not int
        or x["qty"] != 1
        for x in lines
    ):
        # The reference second-item formula does not define arbitrary quantities.
        raise ValueError("BASKET_QUANTITY_OR_LINE_UNSUPPORTED")
    skus = [x["sku"] for x in lines]
    explicit = set(re.findall(r"(?<![\w-])" + SKU + r"(?![\w-])", query.upper()))
    if len(skus) != len(set(skus)) or set(skus) != explicit:
        raise ValueError("BASKET_SUBJECTS_REQUIRE_EXPLICIT_SKUS")
    return sorted((dict(x) for x in lines), key=lambda x: x["sku"])


def quote_context(args, day):
    return {
        "sku": args.get("sku"),
        "qty": args.get("qty", 1),
        "basket_skus": sorted(args.get("basket_skus") or []),
        "on": day.isoformat(),
        "private_context_hash": digest({k: args.get(k) for k in ("customer_phone", "address")}),
    }


def reconcile_basket(lines, receipts, *, request_id, call_date, backend_hash):
    """Only sum a complete, consistent pair of fresh per-unit quote receipts."""
    result = {
        "status": "incomplete",
        "lines": [],
        "unit_quote_sum_vnd": None,
        "all_query_claims_proven": False,
        "decision_promoted": False,
        "warnings": ["UNIT_QUOTES_NOT_BASKET_CHECKOUT", "INVENTORY_AND_ELIGIBILITY_NOT_PROVEN"],
    }
    contexts = set()
    for line in lines:
        matches = [r for r in receipts if r.get("subject_sku") == line["sku"]]
        if len(matches) != 1:
            return result
        r = matches[0]
        c = r.get("quote_context", {})
        observation = r.get("model_observation", {})
        if (
            r.get("request_id") != request_id
            or r.get("backend_hash") != backend_hash
            or r.get("tool") != "pricing.get_quote"
            or r.get("status") != "ok"
            or r.get("call_date") != call_date.isoformat()
            or c.get("on") != call_date.isoformat()
            or c.get("sku") != line["sku"]
            or c.get("qty") != line["qty"]
            or c.get("basket_skus") != sorted(x["sku"] for x in lines if x != line)
            or observation.get("sku") != line["sku"]
            or type(observation.get("final_price_vnd")) is not int
            or observation["final_price_vnd"] < 0
            or not r.get("tool_call_id")
            or not r.get("response_hash")
        ):
            return result
        contexts.add(c.get("private_context_hash"))
        result["lines"].append(
            {
                **line,
                "unit_price_vnd": observation["final_price_vnd"],
                "tool_call_id": r["tool_call_id"],
                "response_hash": r["response_hash"],
                "quote_context_hash": digest(c),
            }
        )
    if (
        len(contexts) != 1
        or None in contexts
        or len({r["tool_call_id"] for r in receipts}) != len(lines)
    ):
        return result
    result["unit_quote_sum_vnd"] = sum(x["qty"] * x["unit_price_vnd"] for x in result["lines"])
    result["status"] = "quoted_unit_sum_not_checkout"
    return result
