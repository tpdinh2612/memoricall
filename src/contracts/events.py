"""Harness events and trusted Memory-policy commands are distinct boundaries."""

from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from src.contracts.conversation import Observation
from src.contracts.records import Advice, ToolState
from src.memory.models import Contract, Fact, Identifier, Namespace, Outcome, Session
from src.memory.privacy import require_safe


class SessionOpen(Contract):
    type: Literal["session_open"] = "session_open"
    session: Session
    call: Literal["call_1", "call_2", "call_3"]


class TurnObservation(Contract):
    type: Literal["observation"] = "observation"
    observation: Observation


class AgentAdvice(Contract):
    type: Literal["agent_advice"] = "agent_advice"
    items: list[Advice] = Field(min_length=1, max_length=50)


class ToolResult(Contract):
    type: Literal["tool_result"] = "tool_result"
    result: ToolState

    @model_validator(mode="after")
    def success_shape(self) -> Self:
        if self.result.status == "error" and self.result.order_id is not None:
            raise ValueError("FAILED_TOOL_CANNOT_CONFIRM_ORDER")
        if self.result.status == "success" and self.result.error_code is not None:
            raise ValueError("SUCCESS_WITH_ERROR")
        return self


class SessionEnd(Contract):
    type: Literal["session_end"] = "session_end"
    summary: str = Field(min_length=1, max_length=800)
    outcome: Outcome
    handed_off: bool = False
    open_items: list[str] = Field(default_factory=list)


class MemoryEvent(Contract):
    namespace: Namespace
    event_id: Identifier
    session_id: Identifier
    turn_id: Identifier
    turn_index: int = Field(ge=0)
    occurred_at: AwareDatetime
    expected_revision: int = Field(ge=0)
    payload: Annotated[
        SessionOpen | TurnObservation | AgentAdvice | ToolResult | SessionEnd,
        Field(discriminator="type"),
    ]

    @model_validator(mode="after")
    def source_binding(self) -> Self:
        p = self.payload
        if not isinstance(p, SessionOpen) and self.turn_index < 1:
            raise ValueError("RUNTIME_TURN_REQUIRED")
        if isinstance(p, SessionOpen):
            if p.session.session_id != self.session_id or p.session.status != "open":
                raise ValueError("SESSION_MISMATCH")
            if p.session.started_at != self.occurred_at or self.turn_index != 0:
                raise ValueError("OPEN_TIME_OR_TURN")
            if p.session.source.kind != "customer":
                raise ValueError("OPEN_SOURCE")
            sources = [p.session.source]
        elif isinstance(p, TurnObservation):
            o = p.observation
            if o.turn_id != self.turn_id or o.turn_index != self.turn_index:
                raise ValueError("TURN_MISMATCH")
            sources = [f.source for f in o.candidate_facts]
        elif isinstance(p, AgentAdvice):
            sources = p.items
        else:
            sources = []
        if any(s.session_id != self.session_id or s.turn_id != self.turn_id for s in sources):
            raise ValueError("SOURCE_MISMATCH")
        require_safe(self.model_dump(mode="json"))
        return self


class FactCommand(Contract):
    """Internal primitive: never deserialize this as an approved NLP observation."""

    namespace: Namespace
    event_id: Identifier
    session_id: Identifier
    turn_id: Identifier
    turn_index: int = Field(ge=1)
    occurred_at: AwareDatetime
    expected_revision: int = Field(ge=1)
    op: Literal["set", "supersede", "delete"]
    fact: Fact | None = None
    target_fact_id: Identifier | None = None

    @model_validator(mode="after")
    def shape(self) -> Self:
        if self.op == "delete":
            if self.fact is not None or self.target_fact_id is None:
                raise ValueError("DELETE_SHAPE")
        else:
            f = self.fact
            if f is None or f.status != "active" or f.valid_to is not None:
                raise ValueError("ACTIVE_FACT_REQUIRED")
            if (self.op == "set" and (f.supersedes or self.target_fact_id)) or (
                self.op == "supersede"
                and (not self.target_fact_id or f.supersedes != self.target_fact_id)
            ):
                raise ValueError("SUPERSEDE_SHAPE")
            if f.source.kind == "seed" or f.source.session_id != self.session_id:
                raise ValueError("RUNTIME_SOURCE_REQUIRED")
            if f.source.kind == "customer" and f.source.turn_id != self.turn_id:
                raise ValueError("TURN_SOURCE_MISMATCH")
            if f.observed_at > self.occurred_at or f.valid_from > self.occurred_at:
                raise ValueError("FUTURE_FACT")
        require_safe(self.model_dump(mode="json"))
        return self


class MemoryWrite(Contract):
    op: Literal["set", "supersede", "delete"]
    key: str
    value: str | int | float | bool
    customer_id: Identifier
    fact_id: Identifier
    source: str


class WriteAck(Contract):
    event_id: Identifier
    status: Literal["applied", "duplicate", "held", "rejected"]
    revision: int = Field(ge=0)
    writes: list[MemoryWrite] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
