"""Reviewed, hash-bound metadata from policy documents and changelog only."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

from src.rag.config import ROOT, digest
from src.rag.models import CorpusError, Metadata, OrderException, Parent, Provenance


def restricted_header(header: str) -> bool:
    folded = "".join(
        c
        for c in unicodedata.normalize("NFD", header.lower().replace("đ", "d"))
        if not unicodedata.combining(c)
    )
    return any(
        word in folded
        for word in (
            "confidential",
            "noi bo",
            "khong cung cap cho khach",
            "khong dung de tu van khach",
        )
    )


class MetadataRegistry:
    def __init__(self, parents: tuple[Parent, ...], path: Path = ROOT / "config/rag_metadata.json"):
        data = path.read_bytes()
        self.rules = json.loads(data)
        self.revision = self.rules["revision"] + ":" + hashlib.sha256(data).hexdigest()
        self.parents = {p.parent_chunk_id: p for p in parents}
        if len(self.parents) != len(parents):
            raise CorpusError("DUPLICATE_PARENT_ID")
        actual = {p.span.source_path: p.span.source_hash for p in parents}
        documents = self.rules["documents"]
        if set(actual) != set(documents):
            raise CorpusError("UNREVIEWED_OR_MISSING_DOCUMENT")
        if any(actual[name] != rule["source_hash"] for name, rule in documents.items()):
            raise CorpusError("METADATA_SOURCE_DRIFT_REVIEW_REQUIRED")
        if not set(self.rules["parents"]) <= set(self.parents):
            raise CorpusError("METADATA_PARENT_MISSING")

    def resolve(self, parent: Parent) -> Metadata:
        if self.parents.get(parent.parent_chunk_id) != parent:
            raise CorpusError("UNREVIEWED_PARENT")
        doc = self.rules["documents"][parent.span.source_path]
        override = self.rules["parents"].get(parent.parent_chunk_id, {})
        values = {**doc, **override}
        disclosure = values["disclosure"]
        if disclosure not in {"public", "restricted", "restock_projection", "policy_projection"}:
            raise CorpusError("INVALID_DISCLOSURE")
        if restricted_header(parent.header) and disclosure == "public":
            raise CorpusError("RESTRICTED_HEADER_CANNOT_BE_PUBLIC")
        if parent.parent_chunk_id in {"NB-01", "NB-03", "NB-04"} and disclosure != "restricted":
            raise CorpusError("INTERNAL_PARENT_CANNOT_BE_PUBLIC")
        mandatory = {"NB-02": "restock_projection", "KM-06": "policy_projection"}
        if parent.parent_chunk_id in mandatory and disclosure != mandatory[parent.parent_chunk_id]:
            raise CorpusError("EXPLICIT_PROJECTION_REQUIRED")
        references = set(values.get("related_parents", []))
        prefixes = {key.rsplit("-", 1)[0] for key in self.parents}
        references.update(
            ref
            for ref in re.findall(r"\b[A-Z]+(?:-[A-Z]+)*-[0-9]{2}\b", parent.body)
            if ref.rsplit("-", 1)[0] in prefixes
        )
        references.discard(parent.parent_chunk_id)
        if not references <= self.parents.keys():
            raise CorpusError("RELATED_SOURCE_MISSING")
        proofs = {**doc.get("proofs", {}), **override.get("proofs", {})}
        provenance = []
        fields = (
            "family",
            "policy_version",
            "disclosure",
            "order_from",
            "order_until",
            "effective_from",
            "publish_from",
            "related_parents",
            "temporal_rules",
            "order_exceptions",
        )
        for name in fields:
            refs = proofs.get(name, ["header", "self"])
            spans = []
            for ref in refs:
                if ref == "header":
                    spans.append(parent.header_span)
                elif ref == "self":
                    spans.append(parent.span)
                elif ref in self.parents:
                    spans.append(self.parents[ref].span)
                else:
                    raise CorpusError("METADATA_PROVENANCE_MISSING")
            provenance.append(
                Provenance(
                    name, "reviewed_source" if name in values else "not_declared", tuple(spans)
                )
            )
        for name in ("order_from", "order_until", "effective_from", "publish_from"):
            if values.get(name):
                date.fromisoformat(values[name])
        if values.get("order_from") and values.get("order_until"):
            if values["order_from"] >= values["order_until"]:
                raise CorpusError("EMPTY_DATE_INTERVAL")
        return Metadata(
            family=values["family"],
            policy_version=values.get("policy_version"),
            disclosure=disclosure,
            order_from=values.get("order_from"),
            order_until=values.get("order_until"),
            effective_from=values.get("effective_from"),
            publish_from=values.get("publish_from"),
            related_parents=tuple(sorted(references)),
            temporal_rules=tuple(values.get("temporal_rules", [])),
            order_exceptions=tuple(
                OrderException(**rule) for rule in values.get("order_exceptions", [])
            ),
            provenance=tuple(provenance),
            revision=self.revision,
        )

    @property
    def rules_hash(self) -> str:
        return digest(self.rules)


def order_in_scope(metadata: Metadata, order_created_on: date) -> bool:
    """Half-open order-version interval; this does not determine return eligibility."""
    return (
        metadata.order_from is None or order_created_on >= date.fromisoformat(metadata.order_from)
    ) and (
        metadata.order_until is None or order_created_on < date.fromisoformat(metadata.order_until)
    )
