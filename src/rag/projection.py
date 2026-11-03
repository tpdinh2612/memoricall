"""Source-bound projections. No caller-supplied public evidence is trusted."""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from pathlib import Path
from typing import cast

from src.contracts.knowledge import SafeEvidence
from src.memory.privacy import require_safe
from src.rag.chunking import PinnedTokenizer, chunk_projection
from src.rag.config import RagConfig, digest
from src.rag.corpus import source_file, verify_parent
from src.rag.metadata import MetadataRegistry
from src.rag.models import Chunk, CorpusError, Parent, Projection, SafeDisclosure, Span

PROJECTION_REVISION = "source-projection/1"


def fragment_span(parent: Parent, fragment: str) -> Span:
    if parent.body.count(fragment) != 1:
        raise CorpusError("PROJECTION_FRAGMENT_NOT_UNIQUE")
    start = parent.body.index(fragment)
    byte_start = parent.body_span.byte_start + len(parent.body[:start].encode("utf-8"))
    return Span(
        parent.span.source_path,
        parent.span.source_hash,
        byte_start,
        byte_start + len(fragment.encode("utf-8")),
        parent.body_span.line_start + parent.body[:start].count("\n"),
        parent.body_span.line_start + parent.body[: start + len(fragment)].count("\n"),
    )


def project(root: Path, parent: Parent, registry: MetadataRegistry) -> Projection | None:
    verify_parent(root, parent)
    metadata = registry.resolve(parent)
    dependencies = {
        s.source_path: s.source_hash for proof in metadata.provenance for s in proof.sources
    }
    dependencies.update(
        {
            registry.parents[key].span.source_path: registry.parents[key].span.source_hash
            for key in metadata.related_parents
        }
    )
    for name, expected in dependencies.items():
        if hashlib.sha256(source_file(root, name).read_bytes()).hexdigest() != expected:
            raise CorpusError("DEPENDENCY_SOURCE_HASH_MISMATCH")
    if metadata.disclosure == "restricted":
        return None
    if metadata.disclosure == "public":
        header, heading, body = parent.header, parent.heading, parent.body
        heading_span = Span(
            parent.span.source_path,
            parent.span.source_hash,
            parent.span.byte_start,
            parent.body_span.byte_start,
            parent.span.line_start,
            parent.span.line_start,
        )
        sources = (parent.header_span, heading_span, parent.body_span)
        context_sources = (parent.header_span, heading_span)
        origins = ((0, len(body), parent.body_span),)
    else:
        rule = registry.rules["projections"].get(parent.parent_chunk_id)
        if not rule or rule["disclosure"] != metadata.disclosure:
            raise CorpusError("PROJECTION_RULE_MISSING")
        sources = tuple(fragment_span(parent, fragment) for fragment in rule["fragments"])
        # Both replacement header and title are reviewed safe text, never raw restricted titles.
        header = parent.header if rule.get("preserve_source_header") else rule["safe_header"]
        heading = rule["safe_heading"]
        context_sources = (parent.header_span,) if rule.get("preserve_source_header") else ()
        body = "\n".join(rule["fragments"])
        mapped, cursor = [], 0
        for fragment, source in zip(rule["fragments"], sources, strict=True):
            mapped.append((cursor, cursor + len(fragment), source))
            cursor += len(fragment) + 1
        origins = tuple(mapped)
        sources = context_sources + sources
    require_safe([header, heading, body])
    revision = PROJECTION_REVISION + ":" + registry.revision
    identity = {
        "parent": parent.parent_chunk_id,
        "header": header,
        "heading": heading,
        "body": body,
        "disclosure": metadata.disclosure,
        "sources": [asdict(s) for s in sources],
        "body_origins": [(a, b, asdict(s)) for a, b, s in origins],
        "metadata_hash": digest(asdict(metadata)),
        "revision": revision,
    }
    return Projection(
        parent.parent_chunk_id,
        header,
        heading,
        body,
        cast(SafeDisclosure, metadata.disclosure),
        sources,
        context_sources,
        origins,
        digest(asdict(metadata)),
        digest(identity),
        revision,
    )


def model_evidence(
    root: Path,
    parent: Parent,
    registry: MetadataRegistry,
    claimed: Projection,
    *,
    chunk: Chunk,
    config: RagConfig,
    tokenizer: PinnedTokenizer,
) -> SafeEvidence:
    """Recompute from bytes at the final boundary; hash/flag alone is insufficient."""
    actual = project(root, parent, registry)
    if actual is None or actual != claimed:
        raise CorpusError("UNVERIFIED_PROJECTION")
    metadata = registry.resolve(parent)
    if chunk not in chunk_projection(actual, metadata, config, tokenizer):
        raise CorpusError("UNVERIFIED_CHUNK")
    return SafeEvidence(
        chunk_id=chunk.chunk_id,
        source_path=parent.span.source_path,
        source_hash=parent.span.source_hash,
        policy_version=metadata.policy_version,
        text=chunk.text.removeprefix(config.embedding.passage_prefix),
        disclosure=actual.disclosure,
        projection_ref=actual.revision + ":" + actual.projection_hash,
    )
