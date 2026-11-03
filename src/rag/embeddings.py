"""Offline pinned E5. Import/constructor never loads torch, tokenizer or model.

Inputs already contain the model-card prefix, including passages compiled by R1.
Unit tests may inject an explicitly named fake; runtime has no fallback provider.
"""

from __future__ import annotations

import hashlib
import math
from collections import OrderedDict
from dataclasses import dataclass
from typing import Protocol

from src.rag.config import RagConfig, digest
from src.rag.models import CorpusError
from src.rag.preflight import cache_root, dependency_check

# Verified R0/R2 cache bytes at the pinned upstream revision, preserved in R3.
PINNED_FILES = {
    "config.json": "69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
    "model.safetensors": "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "special_tokens_map.json": "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "tokenizer_config.json": "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
}


def space_description(config: RagConfig) -> dict:
    return {
        "embedding": config.embedding.model_dump(
            exclude={"cache_dir", "threads", "batch_size", "smoke_timeout_seconds", "device"}
        ),
        "files": PINNED_FILES.copy(),
        "encoder_revision": "e5-mask-mean-l2/1",
        "torch": "2.9.0+cpu",
        "transformers": "4.57.1",
    }


def validate_vector(vector, dimension: int) -> list[float]:
    try:
        values = [float(v) for v in vector]
    except (TypeError, ValueError, OverflowError) as exc:
        raise CorpusError("INVALID_EMBEDDING_VECTOR") from exc
    if len(values) != dimension:
        raise CorpusError("EMBEDDING_DIMENSION_MISMATCH")
    if not all(math.isfinite(v) for v in values):
        raise CorpusError("NONFINITE_EMBEDDING")
    norm = math.sqrt(sum(v * v for v in values))
    if norm == 0:
        raise CorpusError("ZERO_EMBEDDING")
    if abs(norm - 1) >= 0.0001:
        raise CorpusError("EMBEDDING_NOT_NORMALIZED")
    return values


@dataclass(frozen=True)
class EmbeddingBatch:
    space_id: str
    input_hashes: list[str]
    vectors: list[list[float]]

    def validate(self, inputs: list[str], config: RagConfig) -> None:
        if self.space_id != config.embedding.space_id:
            raise CorpusError("EMBEDDING_SPACE_MISMATCH")
        if self.input_hashes != [digest(t) for t in inputs] or len(self.vectors) != len(inputs):
            raise CorpusError("EMBEDDING_INPUT_MISMATCH")
        for vector in self.vectors:
            validate_vector(vector, config.embedding.dimension)


class Embedder(Protocol):
    space_id: str
    description: dict

    def embed_inputs(self, inputs: list[str]) -> EmbeddingBatch: ...


class LocalEmbedder:
    def __init__(self, config: RagConfig):
        self.config = config
        self.space_id = config.embedding.space_id
        self.description = space_description(config)
        self._model = None
        self._tokenizer = None
        # Bounded in-process cache; no raw queries or vectors written to disk.
        self._cache: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self.cache_hits = 0
        self.forward_inputs = 0

    def _load(self) -> None:
        if self._model is not None:
            return
        cfg = self.config.embedding
        if dependency_check()["status"] != "ok":
            raise CorpusError("EMBEDDING_DEPENDENCY_LOCK_MISMATCH")
        snapshot = cache_root(self.config) / ("models--" + cfg.model_id.replace("/", "--"))
        snapshot = snapshot / "snapshots" / cfg.revision
        for name, expected in PINNED_FILES.items():
            path = snapshot / name
            if not path.is_file():
                raise CorpusError("PINNED_MODEL_CACHE_MISSING")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise CorpusError("PINNED_MODEL_CACHE_HASH_MISMATCH")
        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(cfg.threads)
        options = {"local_files_only": True, "trust_remote_code": False}
        tokenizer = AutoTokenizer.from_pretrained(str(snapshot), use_fast=True, **options)
        model = AutoModel.from_pretrained(str(snapshot), use_safetensors=True, **options)
        if model.config.hidden_size != cfg.dimension:
            raise CorpusError("MODEL_DIMENSION_MISMATCH")
        model.to(device=cfg.device, dtype=torch.float32).eval()
        self._tokenizer, self._model = tokenizer, model

    def embed_inputs(self, inputs: list[str]) -> EmbeddingBatch:
        cfg = self.config.embedding
        if not inputs or any(
            not t.startswith((cfg.query_prefix, cfg.passage_prefix)) or not t.strip()
            for t in inputs
        ):
            raise CorpusError("EMBEDDING_PREFIX_REQUIRED")
        self._load()
        import torch
        import torch.nn.functional as functional

        assert self._tokenizer is not None and self._model is not None
        vectors = []
        for start in range(0, len(inputs), cfg.batch_size):
            batch = inputs[start : start + cfg.batch_size]
            missing = list(
                dict.fromkeys(t for t in batch if (self.space_id, digest(t)) not in self._cache)
            )
            if missing:
                tokens = self._tokenizer(
                    missing, padding=True, truncation=False, return_tensors="pt"
                )
                if tokens["input_ids"].shape[1] > cfg.max_input_tokens:
                    raise CorpusError("EMBEDDING_TOKEN_BUDGET_EXCEEDED")
                with torch.inference_mode():
                    output = self._model(**tokens).last_hidden_state
                    mask = tokens["attention_mask"]
                    pooled = (
                        output.masked_fill(~mask[..., None].bool(), 0).sum(1)
                        / mask.sum(1)[..., None]
                    )
                    encoded = functional.normalize(pooled, p=2, dim=1).tolist()
                for text, vector in zip(missing, encoded, strict=True):
                    self._cache[(self.space_id, digest(text))] = validate_vector(
                        vector, cfg.dimension
                    )
                self.forward_inputs += len(missing)
            self.cache_hits += len(batch) - len(missing)
            for text in batch:
                key = (self.space_id, digest(text))
                vectors.append(self._cache[key].copy())
                self._cache.move_to_end(key)
            while len(self._cache) > 256:
                self._cache.popitem(last=False)
        result = EmbeddingBatch(self.space_id, [digest(t) for t in inputs], vectors)
        result.validate(inputs, self.config)
        return result
