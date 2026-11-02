"""Registry and router for validated tool adapters."""

from __future__ import annotations

from typing import Any

from .adapters import ToolAdapter


class ToolRegistry:
    """Register, enable/disable, and execute adapters by their canonical name."""

    def __init__(self, adapters: list[ToolAdapter[Any]] | None = None) -> None:
        self._adapters: dict[str, ToolAdapter[Any]] = {}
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
        return adapter.execute(args)

    @classmethod
    def with_default_tools(cls, **adapter_options: Any) -> "ToolRegistry":
        """Build the minimum six-tool registry using reference mock functions."""

        from .adapters import (
            CallbackAdapter,
            CatalogAdapter,
            CrmAdapter,
            HandoffAdapter,
            InventoryAdapter,
            OrderAdapter,
        )

        adapters = [
            adapter_type(**adapter_options)
            for adapter_type in (
                CrmAdapter,
                CatalogAdapter,
                InventoryAdapter,
                OrderAdapter,
                CallbackAdapter,
                HandoffAdapter,
            )
        ]
        return cls(adapters)
