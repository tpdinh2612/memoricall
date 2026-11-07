"""Shared R1 compiler and verified safe payload for transactional R2 ingest."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from src.rag.chunking import CHUNKER_REVISION, PinnedTokenizer, chunk_projection
from src.rag.config import ROOT, RagConfig, digest
from src.rag.corpus import PARSER_REVISION, read_corpus
from src.rag.metadata import MetadataRegistry
from src.rag.models import Chunk, CorpusError, Parent, Projection
from src.rag.projection import PROJECTION_REVISION, model_evidence, project


def code_hashes() -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((ROOT / "src/rag").glob("*.py"))
    }


def distribution(values: list[int]) -> dict:
    if not values:
        return {"count": 0, "min": None, "max": None, "p50": None, "p95": None, "total": 0}
    ordered = sorted(values)
    return {
        "count": len(values),
        "min": ordered[0],
        "max": ordered[-1],
        "p50": ordered[(len(values) - 1) // 2],
        "p95": ordered[(len(values) - 1) * 95 // 100],
        "total": sum(values),
    }


class DryRun:
    def __init__(
        self,
        config: RagConfig,
        *,
        root: Path = ROOT,
        metadata_path: Path = ROOT / "config/rag_metadata.json",
    ):
        self.config = config
        self.root = root
        self.metadata_path = metadata_path
        self.parents = read_corpus(root)
        self.registry = MetadataRegistry(self.parents, metadata_path)
        # Validate all metadata before loading optional dependencies.
        self.metadata = {p.parent_chunk_id: self.registry.resolve(p) for p in self.parents}
        self.tokenizer = PinnedTokenizer(config)
        self.projections: dict[str, Projection] = {}
        self.chunks: list[Chunk] = []
        for parent in self.parents:
            projection = project(root, parent, self.registry)
            if projection is not None:
                self.projections[parent.parent_chunk_id] = projection
                self.chunks.extend(
                    chunk_projection(
                        projection, self.metadata[parent.parent_chunk_id], config, self.tokenizer
                    )
                )
        if len({c.chunk_id for c in self.chunks}) != len(self.chunks):
            raise CorpusError("DUPLICATE_CHILD_ID")
        from src.rag.promotions import PromotionCalendar

        self.promotion_calendar = PromotionCalendar(
            root, self.registry.rules.get("promotion_guidance"), self.projections
        )
        from src.rag.subjects import ProductContextIndex

        self.product_context = ProductContextIndex(
            root, self.registry.rules.get("product_context"), self.chunks
        )
        # Revalidate every source at the end: don't publish a partially changed snapshot.
        if read_corpus(root) != self.parents:
            raise CorpusError("SOURCE_CHANGED_DURING_DRY_RUN")

    def verify_sources(self) -> None:
        self.promotion_calendar.verify_sources()
        self.product_context.verify_sources()
        if read_corpus(self.root) != self.parents:
            raise CorpusError("SOURCE_CHANGED_DURING_INGEST")
        fresh = MetadataRegistry(self.parents, self.metadata_path)
        if fresh.rules_hash != self.registry.rules_hash:
            raise CorpusError("METADATA_CHANGED_DURING_INGEST")

    def database_snapshot(self) -> dict:
        from src.rag.lexical import lexical_config

        self.verify_sources()
        rows = []
        parents = {p.parent_chunk_id: p for p in self.parents}
        for chunk in self.chunks:
            parent = parents[chunk.parent_chunk_id]
            evidence = model_evidence(
                self.root,
                parent,
                self.registry,
                self.projections[chunk.parent_chunk_id],
                chunk=chunk,
                config=self.config,
                tokenizer=self.tokenizer,
            )
            text = self.config.embedding.passage_prefix + evidence.text
            if digest(text) != chunk.content_hash:
                raise CorpusError("VERIFIED_CONTENT_HASH_MISMATCH")
            rows.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "parent_chunk_id": chunk.parent_chunk_id,
                    "ordinal": chunk.ordinal,
                    "source_path": evidence.source_path,
                    "source_hash": evidence.source_hash,
                    "retrieval_text": text,
                    "content_hash": chunk.content_hash,
                    "projection_hash": chunk.projection_hash,
                    "token_count": chunk.token_count,
                    "metadata": asdict(chunk.metadata),
                    "source_spans": [asdict(s) for s in chunk.sources],
                }
            )
        manifest = self.manifest()
        lexical = lexical_config()
        # Match JSONB round trips (tuple -> list), preserving actual safe text.
        return json.loads(
            json.dumps(
                {
                    "corpus_version": manifest["corpus_version"],
                    "manifest": manifest,
                    "lexical_config": lexical,
                    "lexical_config_hash": digest(lexical),
                    "documents": [
                        {"source_path": k, "source_hash": v}
                        for k, v in sorted(manifest["source_files"].items())
                    ],
                    "chunks": sorted(rows, key=lambda r: r["chunk_id"]),
                }
            )
        )

    def manifest(self) -> dict:
        sources = {p.span.source_path: p.span.source_hash for p in self.parents}
        parents = []
        for parent in self.parents:
            key = parent.parent_chunk_id
            projection = self.projections.get(key)
            parents.append(
                {
                    "parent_chunk_id": key,
                    "span": asdict(parent.span),
                    "header_span": asdict(parent.header_span),
                    "body_span": asdict(parent.body_span),
                    "content_hash": digest(parent.heading + parent.body),
                    "metadata": asdict(self.metadata[key]),
                    "projection_hash": projection.projection_hash if projection else None,
                    "projection_sources": [asdict(s) for s in projection.sources]
                    if projection
                    else [],
                    "child_ids": [c.chunk_id for c in self.chunks if c.parent_chunk_id == key],
                }
            )
        chunks = [
            {
                "chunk_id": c.chunk_id,
                "parent_chunk_id": c.parent_chunk_id,
                "ordinal": c.ordinal,
                "token_count": c.token_count,
                "content_hash": c.content_hash,
                "projection_hash": c.projection_hash,
                "body_ranges": c.body_ranges,
                "source_spans": [asdict(s) for s in c.sources],
            }
            for c in self.chunks
        ]
        identity = {
            "schema_version": "rag-dry-run/1",
            "source_files": sources,
            "auxiliary_sources": {
                **self.promotion_calendar.source_hashes,
                **self.product_context.source_hashes,
            },
            "parser_revision": PARSER_REVISION,
            "chunker_revision": CHUNKER_REVISION,
            "projection_revision": PROJECTION_REVISION,
            "metadata_revision": self.registry.revision,
            "metadata_hash": self.registry.rules_hash,
            "code_hashes": code_hashes(),
            "config_hash": self.config.config_hash,
            "space_id": self.config.embedding.space_id,
            "tokenizer": self.tokenizer.identity,
            "parents": parents,
            "chunks": chunks,
        }
        manifest_hash = digest(identity)
        counts = Counter(c.parent_chunk_id for c in self.chunks)
        parent_lengths = [
            self.tokenizer.count(
                self.config.embedding.passage_prefix + p.header + p.heading + p.body
            )
            for p in self.projections.values()
        ]
        return {
            **identity,
            "manifest_hash": manifest_hash,
            "corpus_version": manifest_hash,
            "counts": {
                "files": len(sources),
                "parents": len(self.parents),
                "projected_parents": len(self.projections),
                "audit_only_parents": len(self.parents) - len(self.projections),
                "unsplit_parents": sum(n == 1 for n in counts.values()),
                "split_parents": sum(n > 1 for n in counts.values()),
                "child_chunks": sum(n for n in counts.values() if n > 1),
                "whole_parent_chunks": sum(n == 1 for n in counts.values()),
                "retrieval_chunks": len(self.chunks),
            },
            "disclosures": dict(
                sorted(Counter(m.disclosure for m in self.metadata.values()).items())
            ),
            "tokens": {
                "safe_parent_inputs": distribution(parent_lengths),
                "retrieval_inputs": distribution([c.token_count for c in self.chunks]),
                "child_inputs": distribution(
                    [c.token_count for c in self.chunks if "#c" in c.chunk_id]
                ),
                "whole_parent_inputs": distribution(
                    [c.token_count for c in self.chunks if "#c" not in c.chunk_id]
                ),
                "includes": "passage prefix + header + heading + body + special tokens",
                "truncation": False,
                "hard_limit": self.config.embedding.max_input_tokens,
                "child_target": self.config.retrieval.child_target_tokens,
                "body_overlap_target": self.config.retrieval.child_overlap_tokens,
            },
            "diagnostics": {
                "unclassified": [],
                "database_used": False,
                "model_forward_used": False,
                "evaluation_questions_used": 0,
                "raw_text_exported": False,
                "target_exceptions": [
                    {
                        "chunk_id": c.chunk_id,
                        "tokens": c.token_count,
                        "reason": "atomic_structure_preserved",
                    }
                    for c in self.chunks
                    if "#c" in c.chunk_id
                    and c.token_count > self.config.retrieval.child_target_tokens
                ],
            },
        }

    def demo(self, parent_id: str) -> dict:
        parent: Parent | None = next(
            (p for p in self.parents if p.parent_chunk_id == parent_id), None
        )
        if parent is None:
            raise CorpusError("DEMO_PARENT_MISSING")
        projection = self.projections.get(parent_id)
        if projection is None:
            return {"parent_chunk_id": parent_id, "decision": "audit_only", "evidence": None}
        children = [c for c in self.chunks if c.parent_chunk_id == parent_id]
        evidence = [
            model_evidence(
                self.root,
                parent,
                self.registry,
                projection,
                chunk=child,
                config=self.config,
                tokenizer=self.tokenizer,
            ).model_dump(mode="json")
            for child in children
        ]
        return {
            "parent_chunk_id": parent_id,
            "source": asdict(parent.span),
            "metadata": asdict(self.metadata[parent_id]),
            "projection_sources": [asdict(s) for s in projection.sources],
            "chunks": [
                {"chunk_id": c.chunk_id, "tokens": c.token_count, "content_hash": c.content_hash}
                for c in self.chunks
                if c.parent_chunk_id == parent_id
            ],
            "evidence": evidence,
        }
