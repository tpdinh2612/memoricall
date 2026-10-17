"""Additive v1 store records. Legacy MEM-001 record shapes remain readable."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, field_validator

from src.contracts.conversation import CandidateFact
from src.memory.models import (
    Contract,
    Customer,
    Fact,
    Identifier,
    IdentityMapping,
    Namespace,
    Outcome,
    Session,
    Source,
)
from src.memory.privacy import PUBLIC_TOOL_NAMES


class Advice(Contract):
    sku: Identifier
    price_quoted_vnd: int | None = Field(default=None, ge=0)
    promo_code: str | None = None
    quoted_on: date
    session_id: Identifier
    turn_id: Identifier
    # Historical agent speech is never a trusted source for customer/business facts.
    kind: Literal["agent_advice"] = "agent_advice"


class ToolState(Contract):
    tool_call_id: Identifier
    name: Identifier
    status: Literal["success", "error"]
    # Only non-sensitive business fields, no raw tool args/customer objects.
    order_id: Identifier | None = None
    error_code: Identifier | None = None

    @field_validator("name")
    @classmethod
    def known_tool(cls, value: str) -> str:
        if value not in PUBLIC_TOOL_NAMES:
            raise ValueError("UNKNOWN_TOOL")
        return value


class WorkingState(Contract):
    record_type: Literal["working"] = "working"
    session_id: Identifier
    customer_id: Identifier | None
    need_id: Identifier | None
    revision: int = Field(ge=1)
    last_turn_index: int = Field(ge=0)
    last_event_at: AwareDatetime
    status: Literal["open", "closed", "handed_off"] = "open"
    current_intent: str | None = None
    normalized_text_redacted: str | None = None
    pending: list[CandidateFact] = Field(default_factory=list)
    accepted_fact_ids: list[Identifier] = Field(default_factory=list)
    advice: list[Advice] = Field(default_factory=list)
    tools: list[ToolState] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)


class Episode(Contract):
    record_type: Literal["episode"] = "episode"
    session_id: Identifier
    customer_id: Identifier | None
    need_id: Identifier | None
    call_date: date
    revision: int = Field(ge=1)
    summary: str
    outcome: Outcome | None
    fact_ids: list[Identifier] = Field(default_factory=list)
    advice: list[Advice] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)
    source: Source


class Profile(Contract):
    customer_id: Identifier
    as_of: AwareDatetime
    facts: list[Fact]


class RepositoryRecord(Contract):
    namespace: Namespace
    record: Annotated[
        Customer | IdentityMapping | Session | Fact | WorkingState | Episode,
        Field(discriminator="record_type"),
    ]
