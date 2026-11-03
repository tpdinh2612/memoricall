"""Local corpus objects. Raw text must never be serialized into shared reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SafeDisclosure = Literal["public", "restock_projection", "policy_projection"]


class CorpusError(ValueError):
    """Stable error codes only: exceptions must not echo source text."""


@dataclass(frozen=True)
class Span:
    source_path: str
    source_hash: str
    byte_start: int
    byte_end: int  # exclusive, original UTF-8 bytes (including CRLF when present)
    line_start: int  # one-based, inclusive
    line_end: int


@dataclass(frozen=True)
class Parent:
    parent_chunk_id: str
    title: str = field(repr=False)
    header: str = field(repr=False)
    body: str = field(repr=False)
    heading: str = field(repr=False)
    span: Span
    header_span: Span
    body_span: Span


@dataclass(frozen=True)
class Provenance:
    field: str
    rule: str
    sources: tuple[Span, ...]


@dataclass(frozen=True)
class OrderException:
    scope: str
    field: str
    value: int
    unit: str
    order_from: str | None
    order_until: str | None


@dataclass(frozen=True)
class Metadata:
    family: str
    policy_version: str | None
    disclosure: str
    order_from: str | None
    order_until: str | None
    effective_from: str | None
    publish_from: str | None
    related_parents: tuple[str, ...]
    temporal_rules: tuple[str, ...]
    order_exceptions: tuple[OrderException, ...]
    provenance: tuple[Provenance, ...]
    revision: str


@dataclass(frozen=True)
class Projection:
    parent_chunk_id: str
    header: str = field(repr=False)
    heading: str = field(repr=False)
    body: str = field(repr=False)
    disclosure: SafeDisclosure
    sources: tuple[Span, ...]
    context_sources: tuple[Span, ...]
    body_origins: tuple[tuple[int, int, Span], ...]
    metadata_hash: str
    projection_hash: str
    revision: str


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    parent_chunk_id: str
    ordinal: int
    text: str = field(repr=False)  # includes passage prefix, header and heading
    body: str = field(repr=False)
    token_count: int
    content_hash: str
    projection_hash: str
    body_ranges: tuple[tuple[int, int], ...]  # character offsets into projected body
    metadata: Metadata
    sources: tuple[Span, ...]
