"""RAG integration contract only; retrieval/projection enforcement is separate."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from src.contracts.scenario_authoring import AuthoringModel, Text
from src.memory.privacy import require_safe

ChunkId = Annotated[
    str, StringConstraints(pattern=r"^[A-Z]+(?:-[A-Z]+)*-[0-9]{2}(?:#[A-Za-z0-9_-]+)?$")
]


class KnowledgeRequest(AuthoringModel):
    knowledge_schema_version: Literal["knowledge/1.0"]
    request_id: Text
    query_redacted: Text
    call_date: date
    order_created_on: date | None = None
    received_on: date | None = None
    sku_refs: list[Text] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def dates_and_pii(self) -> Self:
        require_safe(self.query_redacted)
        if self.order_created_on and self.order_created_on > self.call_date:
            raise ValueError("ORDER_DATE_IN_FUTURE")
        if self.received_on and self.received_on > self.call_date:
            raise ValueError("RECEIVED_DATE_IN_FUTURE")
        if self.received_on and self.order_created_on and self.received_on < self.order_created_on:
            raise ValueError("RECEIVED_BEFORE_ORDER")
        return self


class SafeEvidence(AuthoringModel):
    chunk_id: ChunkId
    source_path: str = Field(pattern=r"^policy/[a-zA-Z0-9_.-]+\.md$")
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy_version: Text | None = None
    text: Text
    disclosure: Literal["public", "restock_projection", "policy_projection"]
    projection_ref: Text | None = None

    @model_validator(mode="after")
    def disclosure_shape(self) -> Self:
        require_safe(self.text)
        parent = self.chunk_id.split("#", 1)[0]
        if parent in {"NB-01", "NB-03", "NB-04"}:
            raise ValueError("INTERNAL_CHUNK_CANNOT_BECOME_MODEL_EVIDENCE")
        required = {"NB-02": "restock_projection", "KM-06": "policy_projection"}
        if parent in required and self.disclosure != required[parent]:
            raise ValueError("EXPLICIT_PROJECTION_REQUIRED")
        if self.disclosure != "public" and not self.projection_ref:
            raise ValueError("PROJECTION_REFERENCE_REQUIRED")
        return self


class KnowledgeResult(AuthoringModel):
    knowledge_schema_version: Literal["knowledge/1.0"]
    request_id: Text
    corpus_version: Text
    decision: Literal["answerable", "needs_clarification", "abstain", "handoff_required"]
    reason: Text
    retrieved_chunk_ids: list[ChunkId] = Field(max_length=10)
    safe_evidence: list[SafeEvidence]
    required_tools: list[
        Literal[
            "catalog.search",
            "inventory.check",
            "pricing.get_quote",
            "order.status",
            "order.update",
            "schedule.callback",
            "handoff.transfer",
        ]
    ] = Field(default_factory=list)
    warnings: list[Text] = Field(default_factory=list)
    latency_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def evidence_boundary(self) -> Self:
        if len(set(self.retrieved_chunk_ids)) != len(self.retrieved_chunk_ids):
            raise ValueError("DUPLICATE_RETRIEVED_CHUNK")
        if any(e.chunk_id not in self.retrieved_chunk_ids for e in self.safe_evidence):
            raise ValueError("EVIDENCE_NOT_IN_RETRIEVAL_AUDIT")
        if self.decision == "answerable" and not self.safe_evidence:
            raise ValueError("ANSWERABLE_REQUIRES_EVIDENCE")
        require_safe([self.reason, self.warnings])
        return self

    def model_view(self) -> dict:
        """Only curated evidence; no private retrieval audit is sent to a model."""
        return self.model_dump(
            mode="json",
            include={"decision", "reason", "safe_evidence", "required_tools", "warnings"},
        )
