"""Safe, structured failures at the live agent boundary."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AgentError(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    code: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=64)
    retryable: bool
    message: str = Field(min_length=1, max_length=200)
    attempt: int = Field(default=0, ge=0)
    execution_state: str | None = None
