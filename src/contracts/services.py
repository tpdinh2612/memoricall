"""Internal service results; policy configuration is not NLP approval metadata."""

from typing import Literal

from pydantic import AwareDatetime, Field, field_validator

from src.contracts.events import MemoryWrite
from src.memory.models import Contract, Identifier, IdentityRequest
from src.memory.privacy import require_safe


class PolicyDecision(Contract):
    index: int = Field(ge=0)
    key: str
    status: Literal["applied", "held"]
    reason: str
    fact_id: str | None = None


class PolicyResult(Contract):
    event_id: Identifier
    status: Literal["applied", "duplicate"]
    revision: int = Field(ge=1)
    decisions: list[PolicyDecision]
    writes: list[MemoryWrite]


class DeleteMemoryRequest(Contract):
    identity: IdentityRequest
    request_id: Identifier
    effective_at: AwareDatetime

    @field_validator("request_id")
    @classmethod
    def safe_request_id(cls, value: str) -> str:
        require_safe(value)
        return value


class DeleteMemoryAck(Contract):
    request_id: Identifier
    status: Literal["applied", "duplicate"]
    # Aggregate counts only: no erased values, text or identifiers in the receipt.
    counts: dict[str, int]
