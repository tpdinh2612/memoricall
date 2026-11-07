"""Source-bound product identities for conditional context, never order ownership.

The existing broker resolver is shared here; no second retriever or price engine.
Only exact catalog identities and reviewed source anchors may add context.
"""

import hashlib
import json
import re

from src.rag.config import digest
from src.rag.models import CorpusError
from src.rag.policy import boundary_safe, fold


def catalog_matches(query, catalog):
    """Exact contiguous source aliases, unique maximal matches; no fuzzy guessing.

    Aliases use the suffix starting at the catalog's brand. Catalog names alone
    may contain parenthesized version/size; those are retained, never discarded.
    Public existence only, never order ownership or variant inference.
    """
    text = fold(query)
    candidates = []
    suffixes = {
        fold(p.get("name", "").split()[-1])
        for p in catalog.get("items", [])
        if isinstance(p.get("name"), str) and p["name"].split()
    }
    heads = set()
    for p in catalog.get("items", []):
        name, brand = p.get("name", ""), p.get("brand", "")
        if isinstance(name, str) and isinstance(brand, str) and brand and brand in name:
            prefix = fold(name[: name.index(brand)]).split()
            if len(prefix) >= 2:
                heads.add(" ".join(prefix[:2]))
    for item in catalog.get("items", []):
        sku, name = item.get("sku"), item.get("name")
        if not isinstance(sku, str) or not isinstance(name, str) or not boundary_safe(name):
            continue
        aliases = [sku, name]
        brand = item.get("brand")
        if isinstance(brand, str) and brand and brand in name:
            aliases.append(name[name.index(brand) :])
        for alias in aliases:
            normalized = " ".join(fold(alias).split())
            for match in re.finditer(r"(?<![\w-])" + re.escape(normalized) + r"(?![\w-])", text):
                # An exact model match must end its noun phrase. A trailing
                # unknown qualifier is not discarded merely because a shorter
                # catalog name matched. These are grammatical query relations,
                # not terms ignored when checking source claim coverage.
                after = text[match.end() :].lstrip()
                if (
                    after
                    and after[0].isalnum()
                    and not re.match(
                        r"(?:co|khong|con|het|gia|size|mau|bao hanh|duoc|dung|"
                        r"va|hay|hoac|voi|thi|thang|tong|do on|khoa tre em|"
                        r"cong suat|pin|khac nhau)\b",
                        after,
                    )
                ):
                    continue
                own_head = (
                    " ".join(fold(name[: name.index(brand)]).split()[:2])
                    if (isinstance(brand, str) and brand and brand in name)
                    else ""
                )
                # A coordinated noun phrase starts a new subject. An earlier
                # product type must not veto a different product in that phrase.
                # Keep attachment words (e.g. "cho") within the phrase so a
                # replacement filter cannot silently become the device itself.
                prefix = re.split(r"[,;.!?]|\b(?:va|hay|hoac)\b", text[: match.start()])[-1]
                if any(
                    h != own_head and re.search(r"\b" + re.escape(h) + r"\b", prefix) for h in heads
                ):
                    continue  # A different catalog entity type precedes this name.
                tail = re.match(r"\s+(\w+)", text[match.end() :])
                if (tail and tail.group(1) in suffixes) or re.match(
                    r"\s+(?:ban\s+)?\d{4}\b", text[match.end() :]
                ):
                    continue  # Extra catalog model qualifier is not part of this alias.
                if fold(query[match.start() : match.end()]) == match.group():
                    candidates.append((normalized, sku, match.span()))
    maximal = [
        (a, s, span)
        for a, s, span in candidates
        if not any(
            a != b and outer[0] <= span[0] and span[1] <= outer[1] for b, _, outer in candidates
        )
    ]
    return maximal


def resolve_catalog_subject(query, catalog):
    """Backward-compatible unique identity resolver used by the trusted broker."""
    maximal = catalog_matches(query, catalog)
    skus = {s for _, s, _ in maximal}
    result = {
        "status": "unique" if len(skus) == 1 else "ambiguous" if skus else "unresolved",
        "sku": next(iter(skus)) if len(skus) == 1 else None,
    }
    if len(skus) == 1:
        alias, sku, (start, end) = max(maximal, key=lambda x: len(x[0]))
        result["canonical_query"] = query[:start] + sku + query[end:]
    return result


class ProductContextIndex:
    """Hash-pinned catalog identity -> source context, not satisfied query claims.

    SKU tables bind on their first column. Non-SKU tables need explicit reviewed
    anchors. An anchor links a subject to a section, never a value to a predicate.
    Public outputs remain the compiler's projections; catalog bytes stay local.
    """

    def __init__(self, root, review, chunks):
        self.root, self.review = root, review
        self.products, self.links, self.source_hashes = {}, {}, {}
        if not review:
            return
        if review["source_path"] != "catalog/products.json":
            raise CorpusError("PRODUCT_CONTEXT_SOURCE_INVALID")
        self.source_hashes = {review["source_path"]: review["source_hash"]}
        self.verify_sources()
        data = (root / review["source_path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != review["source_hash"]:
            raise CorpusError("PRODUCT_CONTEXT_SOURCE_CHANGED")
        for product in json.loads(data)["products"]:
            sku = product["sku"]
            if sku in self.products or not re.fullmatch(r"SKU-[A-Z0-9]+(?:-[A-Z0-9]+)*", sku):
                raise CorpusError("PRODUCT_CONTEXT_SOURCE_INVALID")
            self.products[sku] = product
        by_parent = {}
        for chunk in chunks:
            by_parent.setdefault(chunk.parent_chunk_id, []).append(chunk)
            if chunk.metadata.disclosure != "public" or not chunk.metadata.family.startswith(
                "spec_"
            ):
                continue
            for row in chunk.body.splitlines():
                if not row.strip().startswith("|"):
                    continue
                cells = [c.strip() for c in row.strip().strip("|").split("|")]
                if cells[0] in self.products:
                    self.links.setdefault(cells[0], []).append(
                        {
                            "chunk_id": chunk.chunk_id,
                            "anchor_hash": digest(row),
                            "kind": "literal_sku_row",
                        }
                    )
        for record in review.get("records", []):
            sku, parent, anchor = record["sku"], record["parent"], record["anchor"]
            candidates = by_parent.get(parent, [])
            if sku not in self.products or len(candidates) != 1:
                raise CorpusError("PRODUCT_CONTEXT_REVIEW_INVALID")
            chunk = candidates[0]
            if (
                chunk.metadata.disclosure != "public"
                or not chunk.metadata.family.startswith("spec_")
                or not anchor
                or anchor not in chunk.body
            ):
                raise CorpusError("PRODUCT_CONTEXT_REVIEW_INVALID")
            self.links.setdefault(sku, []).append(
                {
                    "chunk_id": chunk.chunk_id,
                    "anchor_hash": digest(anchor),
                    "kind": "reviewed_section_not_cell_claim",
                }
            )

    def verify_sources(self):
        for path, expected in self.source_hashes.items():
            source = self.root / path
            if source.is_symlink() or source.parent.is_symlink() or not source.is_file():
                raise CorpusError("PRODUCT_CONTEXT_SOURCE_INVALID")
            if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
                raise CorpusError("PRODUCT_CONTEXT_SOURCE_CHANGED")

    def subjects(self, query):
        if not boundary_safe(query):
            return []
        matches = catalog_matches(query, {"items": list(self.products.values())})
        # Ambiguous overlapping aliases cannot supply either identity. Distinct
        # nonoverlapping subjects can each add context; no cross-product claims.
        safe = [
            m
            for m in matches
            if not any(
                m[1] != other[1] and max(m[2][0], other[2][0]) < min(m[2][1], other[2][1])
                for other in matches
            )
        ]
        return list(dict.fromkeys(m[1] for m in sorted(safe, key=lambda x: x[2])))
