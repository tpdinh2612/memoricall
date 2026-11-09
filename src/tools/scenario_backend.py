"""Scenario-isolated BTC tools routed through the validated AGT-002 adapters."""

from __future__ import annotations

from datetime import date
from typing import Any

from src.contracts.btc import BTCMockTools
from src.tools.adapters import (
    CallbackAdapter,
    CatalogAdapter,
    CrmAdapter,
    HandoffAdapter,
    InventoryAdapter,
    OrderAdapter,
    OrderStatusAdapter,
    OrderUpdateAdapter,
    PricingAdapter,
)
from src.tools.registry import ToolRegistry


class ScenarioTools:
    def __init__(self, *, timeout_seconds: float = 3.0) -> None:
        self.business = BTCMockTools()
        self.day = date(2026, 10, 15)
        adapters = []
        for adapter_type in (
            CrmAdapter, CatalogAdapter, InventoryAdapter, PricingAdapter,
            OrderAdapter, OrderStatusAdapter, OrderUpdateAdapter,
            CallbackAdapter, HandoffAdapter,
        ):
            name = adapter_type.tool_name

            def call_backend(_name: str = name, **kwargs: Any) -> dict:
                chosen = date.fromisoformat(kwargs["on"]) if kwargs.get("on") else self.day
                return self.business.execute(_name, kwargs, call_date=chosen)

            adapters.append(
                adapter_type(timeout_seconds=timeout_seconds, function=call_backend)
            )
        self.registry = ToolRegistry(adapters)

    def execute(
        self, name: str, args: dict[str, Any], *, call_date: date,
    ) -> dict[str, Any]:
        self.day = call_date
        data = dict(args)
        if name in {
            "inventory.check", "pricing.get_quote", "order.create", "order.update",
        }:
            data.setdefault("on", call_date.isoformat())
        return self.registry.execute(name, data)
