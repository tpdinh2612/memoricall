"""Timeout-aware adapters around the repository's reference mock functions."""

from __future__ import annotations

from collections.abc import Callable
from queue import Empty, Queue
from threading import Thread
from typing import Any, Generic, TypeVar

from pydantic import ValidationError

from .schemas import (
    CallbackArgs,
    CatalogArgs,
    CrmArgs,
    HandoffArgs,
    InventoryArgs,
    OrderArgs,
<<<<<<< Updated upstream
    QuoteArgs,
    StatusArgs,
=======
    OrderStatusArgs,
    OrderUpdateArgs,
    PricingArgs,
>>>>>>> Stashed changes
    ToolArgs,
    UpdateArgs,
    dump_tool_args,
)

ArgsT = TypeVar("ArgsT", bound=ToolArgs)


class ToolAdapterError(RuntimeError):
    """Stable error raised when validation, execution, or timeout fails."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _reference_function(name: str) -> Callable[..., dict[str, Any]]:
    """Load one reference function without copying catalog values into adapters."""

    try:
        from eval import mock_tools

        return getattr(mock_tools, name)
    except (ImportError, AttributeError) as exc:
        raise ToolAdapterError(
            "backend_unavailable", f"Reference mock {name!r} is unavailable"
        ) from exc


class ToolAdapter(Generic[ArgsT]):  # noqa: UP046 - preserve existing generic adapter API
    """Common enabled/timeout/error behavior for all adapters."""

    tool_name: str
    backend_name: str
    args_model: type[ArgsT]
    ignored_backend_args: frozenset[str] = frozenset()

    def __init__(
        self,
        *,
        enabled: bool = True,
        timeout_seconds: float = 5.0,
        function: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds
        self._function = function

    def execute(self, args: dict[str, Any]) -> dict[str, Any]:
        """Validate exact arguments, invoke the mock, and map failures explicitly."""

        if not self.enabled:
            return {"error": "tool_disabled", "tool": self.tool_name}
        try:
            validated = self.args_model.model_validate(args)
        except ValidationError:
            return {"error": "invalid_args", "tool": self.tool_name}
        try:
            function = self._function or _reference_function(self.backend_name)
            backend_args = {
                key: value
                for key, value in dump_tool_args(validated).items()
                if key not in self.ignored_backend_args
            }
<<<<<<< Updated upstream
            queue: Queue = Queue(maxsize=1)

            def invoke():
                try:
                    queue.put((True, function(**backend_args)))
                except Exception:
                    queue.put((False, None))

            Thread(target=invoke, daemon=True).start()
            try:
                ok, result = queue.get(timeout=self.timeout_seconds)
            except Empty:
                self.enabled = False  # Quarantine: remote/injected side effects may be unknown.
                return {"error": "timeout", "tool": self.tool_name, "outcome_unknown": True}
            if not ok:
                return {"error": "backend_error", "tool": self.tool_name}
=======
            executor = ThreadPoolExecutor(max_workers=1)
            try:
                result = executor.submit(function, **backend_args).result(
                    timeout=self.timeout_seconds
                )
            finally:
                executor.shutdown(wait=False, cancel_futures=True)
>>>>>>> Stashed changes
            if not isinstance(result, dict):
                return {"error": "invalid_backend_result", "tool": self.tool_name}
            return result
        except ToolAdapterError:
            raise
        except Exception:
            return {"error": "backend_error", "tool": self.tool_name}

    def set_enabled(self, enabled: bool) -> None:
        """Change availability for callers that manage an adapter directly."""

        self.enabled = enabled


class CrmAdapter(ToolAdapter[CrmArgs]):
    tool_name, backend_name, args_model = "crm.get_customer", "crm_get_customer", CrmArgs
    ignored_backend_args = frozenset({"on"})


class CatalogAdapter(ToolAdapter[CatalogArgs]):
    tool_name, backend_name, args_model = "catalog.search", "catalog_search", CatalogArgs
    ignored_backend_args = frozenset({"on"})


class InventoryAdapter(ToolAdapter[InventoryArgs]):
    tool_name, backend_name, args_model = "inventory.check", "inventory_check", InventoryArgs


class PricingAdapter(ToolAdapter[PricingArgs]):
    tool_name, backend_name, args_model = "pricing.get_quote", "pricing_get_quote", PricingArgs


class OrderAdapter(ToolAdapter[OrderArgs]):
    tool_name, backend_name, args_model = "order.create", "order_create", OrderArgs


<<<<<<< Updated upstream
class QuoteAdapter(ToolAdapter[QuoteArgs]):
    tool_name, backend_name, args_model = "pricing.get_quote", "pricing_get_quote", QuoteArgs


class StatusAdapter(ToolAdapter[StatusArgs]):
    tool_name, backend_name, args_model = "order.status", "order_status", StatusArgs
    ignored_backend_args = frozenset({"on"})


class UpdateAdapter(ToolAdapter[UpdateArgs]):
    tool_name, backend_name, args_model = "order.update", "order_update", UpdateArgs
=======
class OrderStatusAdapter(ToolAdapter[OrderStatusArgs]):
    tool_name, backend_name, args_model = "order.status", "order_status", OrderStatusArgs
    ignored_backend_args = frozenset({"on"})


class OrderUpdateAdapter(ToolAdapter[OrderUpdateArgs]):
    tool_name, backend_name, args_model = "order.update", "order_update", OrderUpdateArgs
>>>>>>> Stashed changes


class CallbackAdapter(ToolAdapter[CallbackArgs]):
    tool_name, backend_name, args_model = "schedule.callback", "schedule_callback", CallbackArgs
    ignored_backend_args = frozenset({"on"})


class HandoffAdapter(ToolAdapter[HandoffArgs]):
    tool_name, backend_name, args_model = "handoff.transfer", "handoff_transfer", HandoffArgs
    ignored_backend_args = frozenset({"on"})
