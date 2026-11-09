"""Strict Pydantic argument and handoff schemas for tool adapters."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolArgs(BaseModel):
    """Base class rejecting misspelled or unsupported tool arguments."""

    model_config = ConfigDict(extra="forbid")


class CrmArgs(ToolArgs):
    phone: str | None = None
    zalo_id: str | None = None
    fb_id: str | None = None
    on: date | None = None


class CatalogArgs(ToolArgs):
    query: str | None = None
    category: str | None = None
    sku: str | None = None
    max_price_vnd: int | None = Field(default=None, ge=0)
    min_room_area_m2: int | None = Field(default=None, ge=0)
    on: date | None = None
    include_discontinued: bool = False


class InventoryArgs(ToolArgs):
    sku: str
    on: date | None = None


<<<<<<< Updated upstream
class QuoteArgs(InventoryArgs):
=======
class PricingArgs(ToolArgs):
    sku: str
    on: date | None = None
>>>>>>> Stashed changes
    qty: int = Field(default=1, ge=1)
    customer_phone: str | None = None
    address: str | None = None
    basket_skus: list[str] | None = None


<<<<<<< Updated upstream
class StatusArgs(ToolArgs):
    order_id: str | None = None
    customer_phone: str | None = None
    on: date | None = None


class UpdateArgs(ToolArgs):
    order_id: str
    action: Literal["exchange_size", "exchange_product", "return", "update_address"]
    new_variant_sku: str | None = None
    reason: str | None = None
    on: date | None = None


=======
>>>>>>> Stashed changes
class OrderArgs(ToolArgs):
    customer_phone: str
    sku: str
    qty: int = Field(ge=1)
    price_vnd: int = Field(ge=0)
    promo_code: str | None = None
    payment: Literal["COD", "bank", "momo", "zalopay"]
    address: str | None = None
    on: date | None = None
    basket_skus: list[str] | None = None


class OrderStatusArgs(ToolArgs):
    order_id: str | None = None
    customer_phone: str | None = None
    on: date | None = None


class OrderUpdateArgs(ToolArgs):
    order_id: str
    action: str
    new_variant_sku: str | None = None
    reason: str | None = None
    on: date | None = None


class CallbackArgs(ToolArgs):
    customer_phone: str
    callback_at: datetime
    note: str | None = None
    on: date | None = None


class HandoffBrief(BaseModel):
    """The required handoff payload accepted by the reference mock."""

    model_config = ConfigDict(extra="forbid")

    customer_phone: str = Field(pattern=r"^0[0-9]{9}$")
    customer_name: str | None
    customer_id: str | None = None
    channel: str | None = None
    escalation_reason: str
    escalation_reason_detail: str | None = None
    conversation_summary: str = Field(min_length=20, max_length=800)
    product_advised: str | None
    price_quoted_vnd: int | None
    promo_code: str | None = None
    facts_confirmed: dict[str, Any] = Field(default_factory=dict)
    open_questions: list[str]
    sentiment: str | None = None
    next_action: str
    history_refs: list[str] = Field(default_factory=list)
    generated_at: datetime


class HandoffArgs(ToolArgs):
    brief: HandoffBrief
    on: date | None = None


ToolArgsModel = (
<<<<<<< Updated upstream
    CrmArgs
    | CatalogArgs
    | InventoryArgs
    | OrderArgs
    | CallbackArgs
    | HandoffArgs
    | QuoteArgs
    | StatusArgs
    | UpdateArgs
=======
    CrmArgs | CatalogArgs | InventoryArgs | PricingArgs | OrderArgs |
    OrderStatusArgs | OrderUpdateArgs | CallbackArgs | HandoffArgs
>>>>>>> Stashed changes
)


def dump_tool_args(model: ToolArgs) -> dict[str, Any]:
    """Serialize validated arguments using mock-compatible JSON values."""

    output = model.model_dump(mode="json", exclude_none=True)
    if isinstance(model, HandoffArgs):
        # BTC requires these nullable fields, while other optional nulls are invalid.
        output["brief"].update({
            "customer_name": model.brief.customer_name,
            "product_advised": model.brief.product_advised,
            "price_quoted_vnd": model.brief.price_quoted_vnd,
        })
    return output
