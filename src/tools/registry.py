"""Registry and router for validated tool adapters."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from .adapters import ToolAdapter


class ToolRegistry:
    """Register, enable/disable, and execute adapters by their canonical name."""

    def __init__(self, adapters: Sequence[ToolAdapter[Any]] | None = None) -> None:
        self._adapters: dict[str, ToolAdapter[Any]] = {}
        self._private_guard: Callable | None = None
        self.reference_session: Any = None
        for adapter in adapters or []:
            self.register(adapter)

    def register(self, adapter: ToolAdapter[Any], *, replace: bool = False) -> None:
        """Register an adapter, rejecting accidental duplicate names."""

        if adapter.tool_name in self._adapters and not replace:
            raise ValueError(f"Tool already registered: {adapter.tool_name}")
        self._adapters[adapter.tool_name] = adapter

    def set_enabled(self, tool_name: str, enabled: bool) -> None:
        """Turn one registered tool on or off."""

        adapter = self._adapters.get(tool_name)
        if adapter is None:
            raise KeyError(f"Unknown tool: {tool_name}")
        adapter.enabled = enabled

    def execute(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Route one call and return a stable error for an unknown tool."""

        adapter = self._adapters.get(tool_name)
        if adapter is None:
            return {"error": "unknown_tool", "tool": tool_name}
        if tool_name in {"order.status", "order.update"}:
            try:
                allowed = self._private_guard is not None and self._private_guard(args) is True
            except Exception:
                allowed = False
            if not allowed:
                return {"error": "order_access_denied", "tool": tool_name}
        return adapter.execute(args)

    def set_private_guard(self, guard) -> None:
        """Trusted host dependency only; never populated from tool arguments."""
        self._private_guard = guard

    def available(self, tool_name: str) -> bool:
        adapter = self._adapters.get(tool_name)
        return adapter is not None and adapter.enabled

    @classmethod
    def with_reference_session(cls, session) -> ToolRegistry:
        """Explicit opt-in for all RAG tools using one owned BTC session."""
        from functools import partial

        from .adapters import (
            CallbackAdapter,
            CatalogAdapter,
            CrmAdapter,
            HandoffAdapter,
            InventoryAdapter,
            OrderAdapter,
            QuoteAdapter,
            StatusAdapter,
            UpdateAdapter,
        )

        registry = cls(
            [
                kind(
                    function=partial(session.invoke, kind.tool_name),
                    timeout_seconds=session.timeout_seconds + 0.5,
                )
                for kind in (
                    CrmAdapter,
                    CatalogAdapter,
                    InventoryAdapter,
                    QuoteAdapter,
                    StatusAdapter,
                    UpdateAdapter,
                    OrderAdapter,
                    CallbackAdapter,
                    HandoffAdapter,
                )
            ]
        )
        registry.reference_session = session
        return registry

    @classmethod
    def with_default_tools(cls, **adapter_options: Any) -> ToolRegistry:
        """Build the minimum six-tool registry using reference mock functions."""

        from .adapters import (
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

        adapters = [
            adapter_type(**adapter_options)
            for adapter_type in (
                CrmAdapter,
                CatalogAdapter,
                InventoryAdapter,
                PricingAdapter,
                OrderAdapter,
                OrderStatusAdapter,
                OrderUpdateAdapter,
                CallbackAdapter,
                HandoffAdapter,
            )
        ]
        return cls(adapters)
