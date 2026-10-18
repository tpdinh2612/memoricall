"""Runtime NLP contract, separate from evaluator-labelled BTC scenarios."""

from datetime import date
from typing import Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from src.memory.models import Channel, Contract, CustomerSource, FactKey, Identifier, Namespace
from src.memory.privacy import require_safe


class CandidateFact(Contract):
    key: FactKey
    value: str | int | float | bool
    unit: Literal["VND", "m2"] | None = None
    scope_hint: str | None = None
    subject: Literal["self", "household", "third_party"] = "self"
    polarity: Literal["positive", "negative", "unknown"] = "positive"
    certainty: Literal["asserted", "hypothetical", "uncertain"] = "asserted"
    confidence: float = Field(ge=0, le=1)
    source: CustomerSource

    @model_validator(mode="after")
    def value_type(self) -> Self:
        if self.key == "budget_vnd":
            valid = type(self.value) is int and self.value >= 0 and self.unit == "VND"
        elif self.key == "room_area_m2":
            valid = (
                isinstance(self.value, (int, float))
                and not isinstance(self.value, bool)
                and self.value > 0
                and self.unit == "m2"
            )
        elif self.key == "has_children":
            valid = type(self.value) is bool and self.unit is None
        else:
            valid = type(self.value) is str and bool(self.value.strip()) and self.unit is None
        if not valid:
            raise ValueError("CANDIDATE_VALUE_OR_UNIT")
        return self


class Observation(Contract):
    turn_id: Identifier
    turn_index: int = Field(ge=1)
    speaker: Literal["customer"] = "customer"
    input_mode: Literal["clean", "asr_transcript", "chat_teencode"]
    normalized_text_redacted: str = Field(max_length=8000)
    intent: Identifier
    candidate_facts: list[CandidateFact] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def sources(self) -> Self:
        if any(f.source.turn_id != self.turn_id for f in self.candidate_facts):
            raise ValueError("TURN_SOURCE_MISMATCH")
        require_safe(self.model_dump(mode="json"))
        return self


class StructuredConversation(Contract):
    namespace: Namespace
    session_id: Identifier
    call: Literal["call_1", "call_2", "call_3"]
    channel: Channel
    call_date: date
    started_at: AwareDatetime
    turns: list[Observation] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def order_and_sources(self) -> Self:
        indices = [turn.turn_index for turn in self.turns]
        if indices != sorted(set(indices)) or len({t.turn_id for t in self.turns}) != len(indices):
            raise ValueError("TURN_ORDER")
        if self.started_at.date() != self.call_date:
            raise ValueError("CALL_DATE_MISMATCH")
        if any(
            f.source.session_id != self.session_id
            for turn in self.turns
            for f in turn.candidate_facts
        ):
            raise ValueError("SESSION_SOURCE_MISMATCH")
        return self
