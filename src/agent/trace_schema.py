"""Pydantic models for deterministic JSONL agent traces."""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TraceConfig(StrEnum):
    """Supported evaluation configurations."""

    FULL = "full"
    BASELINE_NO_MEMORY = "baseline_no_memory"


class Question(BaseModel):
    """A question asked by the agent and the slot it addresses."""

    model_config = ConfigDict(extra="forbid")

    slot: str
    type: str = Field(pattern=r"^(open|confirm)$")
    text: str


class Claim(BaseModel):
    """A verifiable claim made in a response."""

    model_config = ConfigDict(extra="forbid")

    field: str
    value: Any
    text: str | None = None


class ToolCallTrace(BaseModel):
    """One tool invocation recorded in a turn."""

    model_config = ConfigDict(extra="forbid")

    name: str
    args: dict[str, Any]
    result: Any = None


class Latency(BaseModel):
    """Measured or injected latency values in milliseconds."""

    model_config = ConfigDict(extra="forbid")

    ttft_ms: int = Field(ge=0)
    total_ms: int = Field(ge=0)
    ttfa_ms: int | None = Field(default=None, ge=0)


class MemoryWrite(BaseModel):
    """A deterministic memory mutation with provenance."""

    model_config = ConfigDict(extra="forbid")

    key: str
    value: Any = None
    op: str = Field(pattern=r"^(set|supersede|delete)$")
    source: str
    customer_id: str | None = None


class TraceLog(BaseModel):
    """Required one-line representation of one agent communication turn."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    config: TraceConfig
    scenario_id: str
    call: str = Field(pattern=r"^call_[1-3]$")
    turn: int = Field(ge=1)
    customer_text: str
    agent_text: str
    questions: list[Question]
    claims: list[Claim]
    tool_calls: list[ToolCallTrace]
    latency: Latency
    facts_used: list[str] = Field(default_factory=list)
    call_brief_latency_ms: int | None = Field(default=None, ge=0)
    memory_writes: list[MemoryWrite] = Field(default_factory=list)
    customer_input_mode: str | None = Field(
        default=None, pattern=r"^(clean|asr_transcript|chat_teencode)$"
    )

    def to_jsonl(self) -> str:
        """Serialize deterministically for stable JSONL diffs and evaluation."""

        return json.dumps(
            self.model_dump(exclude_none=True, mode="json"),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
