"""Internal v1 contracts; BTC output/tool contracts remain unchanged."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

VERSION = "1.0"
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)]
Phone = Annotated[str, StringConstraints(pattern=r"^0[0-9]{9}$")]
Channel = Literal["hotline", "chat_fanpage", "zalo_oa", "web_chat", "other"]
Outcome = Literal["hen_goi_lai", "chot_don", "tu_choi", "chuyen_may", "khac"]
Region = Literal["bac", "trung", "nam"]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, hide_input_in_errors=True, allow_inf_nan=False
    )
    schema_version: Literal["1.0"] = VERSION


class Namespace(Contract):
    run_id: Identifier
    config: Literal["full", "baseline_no_memory"]
    scenario_id: Identifier

    @property
    def namespace_id(self) -> str:
        # JSON avoids delimiter collisions in externally supplied IDs.
        return str(uuid5(NAMESPACE_URL, self.model_dump_json()))


class SeedSource(Contract):
    kind: Literal["seed"] = "seed"
    file: Identifier
    record_ref: Identifier
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class CustomerSource(Contract):
    kind: Literal["customer"] = "customer"
    session_id: Identifier
    turn_id: Identifier


class ToolSource(Contract):
    kind: Literal["tool"] = "tool"
    session_id: Identifier
    tool_call_id: Identifier
    result_ref: Identifier


Source = Annotated[SeedSource | CustomerSource | ToolSource, Field(discriminator="kind")]


class Customer(Contract):
    record_type: Literal["customer"] = "customer"
    customer_id: Identifier
    name: str | None = None
    honorific: str | None = None
    region: Region | None = None
    source: Source


class IdentityMapping(Contract):
    record_type: Literal["identity_mapping"] = "identity_mapping"
    identity_id: Identifier
    customer_id: Identifier
    kind: Literal["phone", "zalo_id", "fb_id"]
    value: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    verification: Literal["seed_asserted", "confirmed"] = "seed_asserted"
    source: Source

    @model_validator(mode="after")
    def canonical_value(self) -> Self:
        if self.value != self.value.strip():
            raise ValueError("identity value has surrounding whitespace")
        if self.kind == "phone" and not re.fullmatch(r"0[0-9]{9}", self.value):
            raise ValueError("phone must be a canonical string of ten digits")
        return self


class Session(Contract):
    record_type: Literal["session"] = "session"
    session_id: Identifier
    customer_id: Identifier | None
    need_id: Identifier | None = None
    channel: Channel
    call_date: date
    started_at: datetime | None = None
    ended_at: datetime | None = None
    status: Literal["open", "closed", "handed_off"]
    # Seed summaries are history, never automatically converted to active facts.
    summary: str | None = None
    outcome: Outcome | None = None
    source: Source

    @model_validator(mode="after")
    def times(self) -> Self:
        for value in (self.started_at, self.ended_at):
            if value is not None and value.utcoffset() is None:
                raise ValueError("timestamps must have a timezone")
        if self.started_at and self.ended_at and self.ended_at < self.started_at:
            raise ValueError("ended_at precedes started_at")
        if self.started_at and self.started_at.date() != self.call_date:
            raise ValueError("started_at local date differs from call_date")
        return self


FactKey = Literal[
    "room_area_m2",
    "budget_vnd",
    "has_children",
    "size",
    "color",
    "blocker",
    "selected_product",
    "order_id",
    "payment",
]


class Fact(Contract):
    record_type: Literal["fact"] = "fact"
    fact_id: Identifier
    customer_id: Identifier
    scope_id: Annotated[str, StringConstraints(pattern=r"^(customer|need:[^\s]+|order:[^\s]+)$")]
    subject: Literal["self", "household", "third_party"] = "self"
    key: FactKey
    value: str | int | float | bool
    status: Literal["active", "pending", "superseded", "stale", "retracted"]
    observed_at: datetime
    valid_from: datetime
    valid_to: datetime | None = None
    supersedes: Identifier | None = None
    source: Source

    @model_validator(mode="after")
    def semantics(self) -> Self:
        for value in (self.observed_at, self.valid_from, self.valid_to):
            if value is not None and value.utcoffset() is None:
                raise ValueError("fact timestamps must have a timezone")
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to precedes valid_from")
        if self.supersedes == self.fact_id:
            raise ValueError("fact cannot supersede itself")
        if self.key == "budget_vnd":
            if type(self.value) is not int or self.value < 0:
                raise ValueError("budget_vnd must be a nonnegative integer")
        elif self.key == "room_area_m2":
            if (
                not isinstance(self.value, (int, float))
                or isinstance(self.value, bool)
                or self.value <= 0
            ):
                raise ValueError("room_area_m2 must be positive")
        elif self.key == "has_children":
            if type(self.value) is not bool:
                raise ValueError("has_children must be boolean")
        elif type(self.value) is not str or not self.value.strip():
            raise ValueError("this fact key requires a nonempty string")
        if self.key in ("budget_vnd", "room_area_m2", "selected_product"):
            if not self.scope_id.startswith("need:"):
                raise ValueError("need-specific fact requires need scope")
        if self.key == "order_id" and self.source.kind not in ("tool", "seed"):
            raise ValueError("order_id requires business evidence")
        return self


Record = Annotated[Customer | IdentityMapping | Session | Fact, Field(discriminator="record_type")]


class MemoryRecord(Contract):
    namespace: Namespace
    record: Record


class IdentityRequest(Contract):
    namespace: Namespace
    phone: str | None = None
    zalo_id: str | None = None
    fb_id: str | None = None


class IdentityResult(Contract):
    status: Literal["resolved", "not_found", "ambiguous", "invalid", "conflict"]
    customer_id: Identifier | None = None
    candidate_ids: list[Identifier] = Field(default_factory=list)
    reason: Literal[
        "unique_match",
        "no_match",
        "multiple_matches",
        "invalid_input",
        "identifiers_disagree",
        "unlinked_identity",
    ]
    unlinked_kinds: list[Literal["phone", "zalo_id", "fb_id"]] = Field(default_factory=list)

    @model_validator(mode="after")
    def result_shape(self) -> Self:
        if self.status == "resolved":
            if self.customer_id is None or self.candidate_ids:
                raise ValueError("resolved requires one customer_id and no candidates")
        elif self.customer_id is not None:
            raise ValueError("unresolved identity cannot have a customer_id")
        if len(self.candidate_ids) != len(set(self.candidate_ids)):
            raise ValueError("duplicate candidate IDs")
        if self.status in ("ambiguous", "conflict") and len(self.candidate_ids) < 2:
            raise ValueError("ambiguous/conflict requires at least two candidates")
        if self.status in ("not_found", "invalid") and self.candidate_ids:
            raise ValueError("no candidates for invalid/not_found")
        return self

    def model_view(self) -> dict:
        """Candidate IDs and raw identifiers stay local; this is not authentication."""
        return {
            "schema_version": VERSION,
            "status": self.status,
            "customer_id": self.customer_id,
            "reason": self.reason,
        }
