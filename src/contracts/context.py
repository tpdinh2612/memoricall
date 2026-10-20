"""Context is a store packet, not the later CallBrief generator."""

from pydantic import AwareDatetime, Field

from src.contracts.records import Episode, Profile, WorkingState
from src.memory.models import Contract, Identifier, IdentityRequest


class ContextRead(Contract):
    identity: IdentityRequest
    session_id: Identifier
    scope_ids: list[str] = Field(min_length=1, max_length=100)
    as_of: AwareDatetime
    limit: int = Field(default=20, ge=1, le=100)


class ContextPacket(Contract):
    identity_status: str
    working: WorkingState
    profile: Profile | None = None
    episodes: list[Episode] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
