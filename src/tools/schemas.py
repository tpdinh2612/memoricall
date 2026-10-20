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


class InventoryArgs(ToolArgs):
    sku: str
    on: date | None = None


class OrderArgs(ToolArgs):
    customer_phone: str
    sku: str
    qty: int = Field(ge=1)
    price_vnd: int = Field(ge=0)
    promo_code: str | None = None
    payment: Literal["COD", "bank", "momo", "zalopay"]
    address: str | None = None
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


ToolArgsModel = CrmArgs | CatalogArgs | InventoryArgs | OrderArgs | CallbackArgs | HandoffArgs


def dump_tool_args(model: ToolArgsModel) -> dict[str, Any]:
    """Serialize validated arguments using mock-compatible JSON values."""

    return model.model_dump(mode="json", exclude_none=True)
