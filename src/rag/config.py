"""Validated R0 configuration; evaluation labels are never runtime input."""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class DatabaseConfig(Settings):
    dsn_env: str
    fallback_env: str
    connect_timeout_seconds: int = Field(ge=1, le=30)
    statement_timeout_ms: int = Field(ge=1, le=30000)


class EmbeddingConfig(Settings):
    model_id: Literal["intfloat/multilingual-e5-small"]
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    tokenizer_id: Literal["intfloat/multilingual-e5-small"]
    tokenizer_revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    dimension: Literal[384]
    max_input_tokens: int = Field(ge=1, le=512)
    query_prefix: Literal["query: "]
    passage_prefix: Literal["passage: "]
    pooling: Literal["attention_mask_mean"]
    normalization: Literal["l2"]
    dtype: Literal["float32"]
    device: Literal["cpu"]
    batch_size: int = Field(ge=1, le=8)
    threads: int = Field(ge=1, le=16)
    smoke_timeout_seconds: int = Field(ge=1, le=600)
    cache_dir: str

    @model_validator(mode="after")
    def same_revision(self):
        if self.revision != self.tokenizer_revision:
            raise ValueError("MODEL_TOKENIZER_REVISION_MISMATCH")
        return self

    @property
    def space_id(self) -> str:
        # Scheduling/cache location do not change the mathematical embedding space.
        return digest(
            self.model_dump(
                exclude={
                    "cache_dir",
                    "threads",
                    "batch_size",
                    "smoke_timeout_seconds",
                    "device",
                }
            )
        )


class RetrievalConfig(Settings):
    baseline: Literal["bm25"]
    dense: Literal["exact_cosine"]
    candidate_count: int = Field(ge=1)
    top_k: int = Field(ge=1, le=10)
    child_target_tokens: int = Field(ge=1, le=512)
    child_overlap_tokens: int = Field(ge=0)
    hybrid: bool
    rrf_k: int = Field(default=30, ge=1, le=1000)
    rrf_lexical_weight: float = Field(default=0.5, gt=0, le=5)
    fuzzy: Literal[False]
    reranker: Literal[False]

    @model_validator(mode="after")
    def budgets(self):
        if self.candidate_count < self.top_k:
            raise ValueError("CANDIDATE_BUDGET_TOO_SMALL")
        if self.child_overlap_tokens >= self.child_target_tokens:
            raise ValueError("INVALID_OVERLAP")
        return self


class AnswerConfig(Settings):
    provider: Literal["unconfigured"]


class ServiceConfig(Settings):
    mode: Literal["dense", "bm25", "hybrid_rrf"] = "dense"
    deadline_ms: int = Field(default=45000, ge=1, le=240000)
    expanded_candidate_count: int = Field(default=60, ge=10, le=1000)
    policy_revision: Literal[
        "bound-claims/3",
        "bound-claims/4",
        "bound-claims/5",
        "bound-claims/6",
        "bound-claims/7",
        "bound-claims/8",
        "bound-claims/9",
    ] = "bound-claims/9"


class RagConfig(Settings):
    schema_version: Literal["rag-config/1.0"]
    corpus_dir: Literal["policy"]
    database: DatabaseConfig
    embedding: EmbeddingConfig
    retrieval: RetrievalConfig
    answer: AnswerConfig
    service: ServiceConfig = Field(default_factory=ServiceConfig)

    @model_validator(mode="after")
    def service_budgets(self):
        if self.retrieval.hybrid != (self.service.mode == "hybrid_rrf"):
            raise ValueError("HYBRID_MODE_MUST_BE_EXPLICIT")
        if self.service.expanded_candidate_count < self.retrieval.candidate_count:
            raise ValueError("EXPANDED_CANDIDATE_BUDGET_TOO_SMALL")
        return self

    @property
    def config_hash(self) -> str:
        return digest(self.model_dump())


def load_config(path: Path = ROOT / "config/rag.toml") -> RagConfig:
    with path.open("rb") as stream:
        return RagConfig.model_validate(tomllib.load(stream))
