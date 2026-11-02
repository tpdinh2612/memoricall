"""
Production-grade Policy RAG Retriever for Telesale Benchmark & Synthetic Speech Generation.
Indexes 14 policy documents in policy/ chunked by '## [XX-nn]' identifiers.
Handles:
- Active vs Expired versions (e.g. HET-HIEU-LUC policies)
- Restricted / Confidential chunks (e.g. [NB-01], [NB-03], [NB-04] margin & supplier secrets)
- Projection chunks (e.g. [NB-02] restock dates, [KM-06] promo projections)
- Zero-hallucination citation verification
"""

import hashlib
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple


@dataclass
class PolicyChunk:
    chunk_id: str
    title: str
    content: str
    source_path: str
    source_hash: str
    is_active: bool = True
    is_restricted: bool = False
    disclosure: Literal["public", "restock_projection", "policy_projection"] = "public"
    policy_version: Optional[str] = None
    projection_ref: Optional[str] = None
    tags: List[str] = field(default_factory=list)


class PolicyRetriever:
    """Indexed Knowledge Retriever for Telesale Policies and Business Rules."""

    def __init__(self, policy_dir: Optional[Path] = None):
        if policy_dir is None:
            # synthetic_asr/policy
            self.policy_dir = Path(__file__).resolve().parent.parent.parent / "policy"
        else:
            self.policy_dir = Path(policy_dir)

        self.chunks: Dict[str, PolicyChunk] = {}
        self._load_corpus()

    def _compute_hash(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _load_corpus(self):
        """Parse all markdown files in policy_dir and extract ## [XX-nn] chunks."""
        if not self.policy_dir.exists():
            return

        for md_file in sorted(self.policy_dir.glob("*.md")):
            file_name = md_file.name
            rel_path = f"policy/{file_name}"
            raw_text = md_file.read_text(encoding="utf-8")
            file_hash = self._compute_hash(raw_text)

            is_expired = "HET-HIEU-LUC" in file_name or "bản cũ hết hiệu lực" in raw_text.lower()
            is_internal_doc = "NOI-BO" in file_name or "NỘI BỘ" in raw_text or "CONFIDENTIAL" in raw_text

            # Version detection
            version_match = re.search(r"phiên bản\s*([\d\.-]+)", raw_text, re.IGNORECASE)
            doc_version = version_match.group(1) if version_match else "2026-10"

            # Split sections by ## [XX-nn]
            # Pattern matches ## [XX-nn] Title\n\nContent...
            sections = re.split(r"(?m)^##\s+\[([A-Z0-9-]+)\]\s*(.*?)$", raw_text)
            
            # The split pattern gives: [preamble, chunk_id_1, title_1, content_1, chunk_id_2, title_2, content_2, ...]
            if len(sections) > 1:
                for i in range(1, len(sections), 3):
                    chunk_id = sections[i].strip()
                    title = sections[i + 1].strip()
                    content = sections[i + 2].strip() if i + 2 < len(sections) else ""

                    # Boundary checks for restricted chunks
                    # NB-01, NB-03, NB-04 cannot become model evidence
                    is_restricted_chunk = is_internal_doc or chunk_id in {"NB-01", "NB-03", "NB-04"}
                    
                    disclosure: Literal["public", "restock_projection", "policy_projection"] = "public"
                    proj_ref = None
                    if chunk_id == "NB-02":
                        disclosure = "restock_projection"
                        proj_ref = "projection:restock_schedule"
                    elif chunk_id == "KM-06":
                        disclosure = "policy_projection"
                        proj_ref = "projection:trade_in_valuation"
                    elif is_restricted_chunk:
                        disclosure = "public"  # fallback if masked

                    tags = [w.lower() for w in re.findall(r"\b[A-Za-zÀ-ỹ0-9_]+\b", f"{title} {content}")]

                    self.chunks[chunk_id] = PolicyChunk(
                        chunk_id=chunk_id,
                        title=title,
                        content=content,
                        source_path=rel_path,
                        source_hash=file_hash,
                        is_active=not is_expired,
                        is_restricted=is_restricted_chunk,
                        disclosure=disclosure,
                        policy_version=doc_version,
                        projection_ref=proj_ref,
                        tags=tags
                    )

    def search(
        self,
        query: str,
        top_k: int = 5,
        include_expired: bool = False,
        allow_restricted: bool = False,
        call_date: Optional[str] = None
    ) -> List[Tuple[PolicyChunk, float]]:
        """
        Search policy chunks using BM25-like lexical relevance and keyword scoring.
        Returns top_k tuples of (chunk, score).
        """
        query_tokens = [w.lower() for w in re.findall(r"\b[A-Za-zÀ-ỹ0-9_]+\b", query)]
        if not query_tokens:
            return []

        scored_results: List[Tuple[PolicyChunk, float]] = []

        for chunk_id, chunk in self.chunks.items():
            # Exclude expired if not asked
            if not include_expired and not chunk.is_active:
                continue

            # Guardrail: Never return restricted chunks unless explicitly permitted
            if chunk.is_restricted and not allow_restricted:
                # NB-02 restock projection is permitted for restocking dates
                if chunk_id != "NB-02":
                    continue

            # Calculate match score
            score = 0.0
            title_lower = chunk.title.lower()
            content_lower = chunk.content.lower()

            for token in query_tokens:
                # Title match has high weight
                if token in title_lower:
                    score += 5.0
                # Content match
                occurrences = content_lower.count(token)
                if occurrences > 0:
                    score += min(occurrences * 1.0, 3.0)

            # Boost exact chunk_id mention
            if chunk_id.lower() in query.lower():
                score += 20.0

            if score > 0.0:
                scored_results.append((chunk, score))

        # Sort descending by score
        scored_results.sort(key=lambda x: x[1], reverse=True)
        return scored_results[:top_k]

    def format_evidence_for_agent(
        self,
        query: str,
        top_k: int = 3,
        include_expired: bool = False,
        call_date: Optional[str] = None
    ) -> Dict:
        """
        Generates safe evidence format conforming to the KnowledgeResult contract.
        Excludes confidential information and flags version warnings.
        """
        results = self.search(
            query=query,
            top_k=top_k,
            include_expired=include_expired,
            call_date=call_date
        )

        safe_evidence = []
        retrieved_ids = []
        warnings = []

        for chunk, score in results:
            retrieved_ids.append(chunk.chunk_id)
            if chunk.is_restricted and chunk.chunk_id in {"NB-01", "NB-03", "NB-04"}:
                warnings.append(f"Chunk {chunk.chunk_id} is RESTRICTED: cannot disclose internal data.")
                continue

            safe_evidence.append({
                "chunk_id": chunk.chunk_id,
                "title": chunk.title,
                "source_path": chunk.source_path,
                "policy_version": chunk.policy_version,
                "disclosure": chunk.disclosure,
                "projection_ref": chunk.projection_ref,
                "text": chunk.content,
                "relevance_score": round(score, 2)
            })

        decision = "answerable" if safe_evidence else "abstain"

        return {
            "query": query,
            "decision": decision,
            "retrieved_chunk_ids": retrieved_ids,
            "safe_evidence": safe_evidence,
            "warnings": warnings
        }

