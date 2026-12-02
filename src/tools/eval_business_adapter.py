"""Evaluation-only adapter around BTC's deterministic reference business tools.

This module is imported only by M1_EVAL_MODE processes. It binds every call to
the scenario call date and customer, and keeps mock order state customer-scoped.
"""

from __future__ import annotations

from datetime import date
from threading import RLock
from typing import Any

from eval import mock_tools


_STATE_LOCK = RLock()


class EvaluationBusinessAdapter:
    def __init__(self, phone: str, call_date: date) -> None:
        self.phone = phone
        self.call_date = call_date.isoformat()

    @staticmethod
    def _public_quote(result: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in result.items()
                if not key.startswith("_")}

    def canonical_args(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Return the actual bound arguments passed to the reference tool."""
        if name == "catalog_search":
            return {key: value for key, value in args.items() if value is not None}
        if name == "inventory_check":
            return {"sku": args.get("sku"), "on": self.call_date}
        if name == "crm_get_customer":
            return {"phone": self.phone}
        if name == "pricing_get_quote":
            return {"sku": args.get("sku"),
                    "qty": args.get("qty", args.get("quantity", 1)),
                    "customer_phone": self.phone, "address": args.get("address"),
                    "basket_skus": args.get("basket_skus"), "on": self.call_date}
        if name == "pricing_quote_order":
            return {"lines": args.get("lines", []), "customer_phone": self.phone,
                    "address": args.get("address"), "on": self.call_date}
        if name == "order_status":
            return {"order_id": args.get("order_id"), "customer_phone": self.phone}
        if name == "order_create":
            return {"customer_phone": self.phone, "sku": args.get("sku"),
                    "qty": args.get("qty", args.get("quantity", 1)),
                    "price_vnd": args.get("price_vnd"),
                    "payment": args.get("payment", "COD"),
                    "address": args.get("address"), "on": self.call_date}
        if name == "order_update":
            return {"order_id": args.get("order_id"), "action": args.get("action"),
                    "new_variant_sku": args.get("new_variant_sku"),
                    "reason": args.get("reason"), "on": self.call_date}
        return dict(args)

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Execute an agent tool with the bound historical date and identity."""
        if name == "catalog_search":
            return mock_tools.catalog_search(
                query=args.get("query"), category=args.get("category"),
                sku=args.get("sku"), max_price_vnd=args.get("max_price_vnd"),
                min_room_area_m2=args.get("min_room_area_m2"),
                include_discontinued=bool(args.get("include_discontinued", False)),
            )
        if name == "inventory_check":
            result = mock_tools.inventory_check(str(args.get("sku", "")), self.call_date)
            return {**result, "found": "error" not in result,
                    "stock_qty": result.get("qty"), "stock_as_of": self.call_date,
                    "is_current": True, "checked_at": self.call_date}
        if name == "crm_get_customer":
            return mock_tools.crm_get_customer(phone=self.phone)
        if name == "pricing_get_quote":
            return self._public_quote(mock_tools.pricing_get_quote(
                str(args.get("sku", "")), on=self.call_date,
                qty=int(args.get("qty", args.get("quantity", 1))),
                customer_phone=self.phone, address=args.get("address"),
                basket_skus=args.get("basket_skus"),
            ))
        if name == "pricing_quote_order":
            return self._public_quote(mock_tools.pricing_quote_order(
                args.get("lines", []), on=self.call_date,
                customer_phone=self.phone, address=args.get("address"),
            ))
        if name == "order_create":
            qty = int(args.get("qty", args.get("quantity", 1)))
            effective = {"customer_phone": self.phone, "sku": args.get("sku"),
                         "qty": qty, "price_vnd": args.get("price_vnd"),
                         "payment": args.get("payment", "COD"),
                         "address": args.get("address"), "on": self.call_date}
            if args.get("lines") is not None:
                effective["lines"] = args["lines"]
                effective["basket_skus"] = args.get("basket_skus")
            with _STATE_LOCK:
                return mock_tools.order_create(**effective)
        if name == "order_status":
            order_id = args.get("order_id")
            with _STATE_LOCK:
                result = mock_tools.order_status(order_id=order_id,
                                                 customer_phone=self.phone)
            # The reference helper accepts order_id OR phone. Enforce ownership
            # here so a foreign order ID cannot reveal another customer's data.
            customer = mock_tools.crm_get_customer(phone=self.phone)
            owned_ids = {order.get("order_id") for order in customer.get("orders", [])}
            owned_ids.update(order.get("order_id") for order in mock_tools._ORDERS.values()
                             if order.get("customer_phone") == self.phone)
            owned = [order for order in result.get("orders", [])
                     if order.get("order_id") in owned_ids]
            if order_id and not any(order.get("order_id") == order_id for order in owned):
                owned = []
            return {"orders": owned}
        if name == "order_update":
            with _STATE_LOCK:
                customer = mock_tools.crm_get_customer(phone=self.phone)
                owned_ids = {order.get("order_id") for order in customer.get("orders", [])}
                owned_ids.update(order.get("order_id") for order in mock_tools._ORDERS.values()
                                 if order.get("customer_phone") == self.phone)
                if args.get("order_id") not in owned_ids:
                    return {"error": "order_not_found"}
                return mock_tools.order_update(
                    str(args.get("order_id", "")), str(args.get("action", "")),
                    new_variant_sku=args.get("new_variant_sku"),
                    reason=args.get("reason"), on=self.call_date,
                )
        return {"error": "unknown_tool"}
