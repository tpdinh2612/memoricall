"""KnowledgeRequest -> KnowledgeResult with source verification and a hard deadline.

The production worker owns the existing compiler/repository/retriever/embedder.
It is persistent (model/input cache reused) and terminated on timeout. No external
provider is called. The synchronous engine is exposed for deterministic unit tests.
"""

from __future__ import annotations

import multiprocessing as mp
import re
import secrets
import threading
from time import monotonic
from typing import Any

from src.contracts.knowledge import KnowledgeRequest, KnowledgeResult, SafeEvidence
from src.rag.config import RagConfig, digest, load_config
from src.rag.ingest import DryRun, code_hashes
from src.rag.models import CorpusError
from src.rag.policy import (
    allowed,
    boundary_safe,
    classify,
    covered_facets,
    fold,
    guidance_intent,
    initial_decision,
    recommendation_rows,
    scope_supported,
    subject_body,
    table_claims,
)
from src.rag.repository import RagRepository, database_url


def result_for(request, version, decision, reason, tools=(), warnings=(), evidence=()):
    return KnowledgeResult(
        knowledge_schema_version="knowledge/1.0",
        request_id=request.request_id,
        corpus_version=version,
        decision=decision,
        reason=reason,
        retrieved_chunk_ids=[e.chunk_id for e in evidence],
        safe_evidence=list(evidence),
        required_tools=list(tools),
        warnings=list(warnings),
        latency_ms=0,
    )


class SearchEngine:
    """Internal synchronous implementation. Call KnowledgeService for a deadline."""

    def __init__(self, repository, compiler, retriever=None):
        self.repository, self.compiler, self.retriever = repository, compiler, retriever
        self.config = repository.config
        self._code_identity = code_hashes()
        self._expected = compiler.database_snapshot()
        self._config_identity = self.config.config_hash
        if code_hashes() != self._code_identity:
            raise CorpusError("SERVICE_PROCESS_RESTART_REQUIRED")

    def search(self, request: KnowledgeRequest, *, verified_fields=frozenset()):
        result, trace = self._search(request, verified_fields=verified_fields)
        # Enrich a pending commerce request from source relations only. The
        # retriever's original query/ranking and all four decisions stay intact.
        if (
            result.decision == "needs_clarification"
            and set(result.required_tools) & {"pricing.get_quote", "inventory.check"}
            and boundary_safe(request.query_redacted)
        ):
            result = self._product_context(request, result, trace)
        return result, trace

    def _product_context(self, request, result, trace):
        run = self.compiler
        index = run.product_context
        subjects = index.subjects(request.query_redacted)
        trace["product_subjects"] = subjects
        trace["product_context_witnesses"] = []
        if not subjects:
            return result
        products = [index.products[s] for s in subjects]
        evidence = list(result.safe_evidence)
        present = {e.chunk_id.split("#", 1)[0] for e in evidence}
        chunks = {c.chunk_id: c for c in run.chunks}
        proposals = []
        # Existing query guidance remains first. Give explicit subjects their
        # source context before optional offers, so speculative promotions do not
        # crowd another requested product out of the finite evidence budget.
        for sku in subjects:
            for link in index.links.get(sku, []):
                proposals.append(
                    (
                        chunks[link["chunk_id"]].parent_chunk_id,
                        link["chunk_id"],
                        {
                            "sku": sku,
                            **link,
                        },
                    )
                )
        if "pricing.get_quote" in result.required_tools:
            for parent, bindings in run.promotion_calendar.product_guidance(
                products, request.call_date
            ):
                proposals.append((parent, None, {"program_bindings": bindings}))
        inspected_ids = set(trace.get("candidate_inspected_ids", []))
        skipped = False
        for parent, child_id, witness in proposals:
            if parent in present:
                # A retained parent does not imply every product row in that
                # parent is present. Keep the one-parent budget explicit.
                if child_id and child_id not in {e.chunk_id for e in evidence}:
                    skipped = True
                continue
            group = [parent, *run.metadata[parent].related_parents]
            additions = []
            blocked = False
            for related in dict.fromkeys(group):
                if related in present:
                    continue
                why = allowed(
                    run.metadata[related],
                    request,
                    classify(request),
                    promotion_reviewed=run.promotion_calendar.permits_guidance(
                        related, request.call_date
                    ),
                )
                if why:
                    blocked = True
                    break
                items = run.demo(related)["evidence"] or []
                if related == parent and child_id:
                    items = [x for x in items if x["chunk_id"] == child_id]
                if len(items) != 1 or not boundary_safe(items[0]["text"]):
                    blocked = True
                    break
                additions.append(SafeEvidence.model_validate(items[0]))
            if (
                blocked
                or not additions
                or len(evidence) + len(additions) > request.top_k
                or len(inspected_ids | {e.chunk_id for e in additions})
                > self.config.service.expanded_candidate_count
            ):
                skipped = True
                continue
            evidence.extend(additions)
            present.update(e.chunk_id.split("#", 1)[0] for e in additions)
            inspected_ids.update(e.chunk_id for e in additions)
            trace["product_context_witnesses"].append(
                {
                    "parent": parent,
                    "catalog_sources": index.source_hashes,
                    **witness,
                    "role": "conditional_source_context_not_claim_completion",
                }
            )
            trace["expansions"].extend(
                {
                    "chunk_id": e.chunk_id,
                    "origin": "source_product_relation",
                    "from_parent": parent,
                }
                for e in additions
            )
        run.verify_sources()
        if code_hashes() != self._code_identity:
            raise CorpusError("SERVICE_PROCESS_RESTART_REQUIRED")
        trace["candidate_inspected_count"] = len(inspected_ids)
        trace["candidate_inspected_ids"] = sorted(inspected_ids)
        trace["product_context_partial"] = skipped
        trace["all_query_claims_proven"] = False
        trace["evidence_complete"] = False
        if not trace["product_context_witnesses"]:
            return result.model_copy(
                update={
                    "warnings": list(
                        dict.fromkeys(
                            [
                                *result.warnings,
                                *(["PRODUCT_CONTEXT_PARTIAL"] if skipped else []),
                            ]
                        )
                    )
                }
            )
        trace["evidence_role"] = "conditional_guidance_not_query_resolution"
        warnings = [
            *result.warnings,
            "PRODUCT_CONTEXT_NOT_QUOTE_OR_STOCK",
            "QUERY_CLAIMS_NOT_FULLY_VERIFIED",
        ]
        if skipped:
            warnings.append("PRODUCT_CONTEXT_PARTIAL")
        return result.model_copy(
            update={
                "safe_evidence": evidence,
                "retrieved_chunk_ids": [e.chunk_id for e in evidence],
                "warnings": list(dict.fromkeys(warnings)),
            }
        )

    def _search(self, request: KnowledgeRequest, *, verified_fields=frozenset()):
        config, run = self.config, self.compiler
        # Recompute projections/content/manifest using the SAME compiler as ingest.
        # Equality includes version, code/config, source bytes, metadata and input hashes.
        if code_hashes() != self._code_identity or config.config_hash != self._config_identity:
            raise CorpusError("SERVICE_PROCESS_RESTART_REQUIRED")
        run.verify_sources()
        expected = self._expected
        snapshot = self.repository.snapshot(dense=config.service.mode in {"dense", "hybrid_rrf"})
        if snapshot["corpus_version"] != expected["corpus_version"]:
            raise CorpusError("SERVICE_REINGEST_REQUIRED")
        if any(snapshot[k] != expected[k] for k in ("manifest", "chunks", "documents")):
            raise CorpusError("SERVICE_SOURCE_SNAPSHOT_MISMATCH")
        version = snapshot["corpus_version"]
        if config.service.mode in {"dense", "hybrid_rrf"}:
            assert self.retriever is not None
            ranking = self.retriever.search(request.query_redacted, 10, version=version)
            audit = ranking["child_hits"]
            if config.service.mode == "hybrid_rrf":
                from src.rag.lexical import BM25Snapshot
                from src.rag.retrieval import fuse_rankings

                ranking = fuse_rankings(
                    ranking,
                    BM25Snapshot(snapshot).candidates(request.query_redacted),
                    snapshot,
                    k=config.retrieval.rrf_k,
                    lexical_weight=config.retrieval.rrf_lexical_weight,
                )
                audit = ranking["hits"]
        else:
            # Reuse BM25Snapshot. It exposes a full unique-parent ranking only for
            # service candidate collection, preserving the public CLI top-k limit.
            from src.rag.lexical import BM25Snapshot

            ranking = BM25Snapshot(snapshot).candidates(request.query_redacted)
            audit = ranking["hits"]
        if ranking["corpus_version"] != version:
            raise CorpusError("SERVICE_RANKING_VERSION_MISMATCH")
        rows = {c["chunk_id"]: c for c in snapshot["chunks"]}
        clean_audit = []
        for position, hit in enumerate(audit, 1):
            row = rows.get(hit["chunk_id"])
            if row is None or any(
                hit[k] != row[k]
                for k in ("parent_chunk_id", "source_path", "source_hash", "content_hash")
            ):
                raise CorpusError("SERVICE_FORGED_CANDIDATE")
            clean_audit.append(
                {
                    k: hit[k]
                    for k in (
                        "chunk_id",
                        "parent_chunk_id",
                        "source_path",
                        "source_hash",
                        "content_hash",
                        "score",
                    )
                }
                | {"rank": position}
            )
        audit = clean_audit
        # No free text or request identity in local audit; model_view excludes it.
        trace = {
            "schema_version": "rag-service-trace/1",
            "status": "ok",
            "backend": ranking["backend"],
            "mode": config.service.mode,
            "config_hash": config.config_hash,
            "policy_revision": config.service.policy_revision,
            "corpus_version": version,
            "space_id": config.embedding.space_id if config.service.mode != "bm25" else None,
            "candidate_budget": config.retrieval.candidate_count,
            "expanded_candidate_budget": config.service.expanded_candidate_count,
            "deadline_ms": config.service.deadline_ms,
            "ranking": audit,
            "component_rankings": ranking.get("component_rankings", {}),
            "parent_component_ranks": ranking.get("parent_component_ranks", {}),
            "rrf": ranking.get("rrf"),
            "filtered": [],
            "expansions": [],
            "claim_witnesses": [],
            "table_witnesses": [],
            "recommendation_witnesses": [],
            "answer_generated": False,
            "external_provider_used": False,
            "qa_labels_used": False,
        }
        intent = classify(request)
        trace["intent"] = intent.topic
        trace["required_claims"] = list(intent.facets)
        early = initial_decision(request, intent)
        if (
            "order_created_on" in verified_fields
            and intent.specific_order
            and not request.received_on
            and early
            and "RECEIPT_DATE_REQUIRED" in early[3]
        ):
            early = None  # Select conditional policy, never conclude receipt eligibility.
        trace["verified_fields"] = sorted(verified_fields)
        guidance = guidance_intent(request, intent) if early else None
        if early and guidance is None:
            return result_for(request, version, early[0], early[1], early[2], early[3]), trace
        if guidance is not None:
            intent = guidance
            trace["guidance_topic"] = guidance.topic
            trace["required_claims"] = list(guidance.facets)
            trace["evidence_role"] = "conditional_guidance_not_query_resolution"
        accepted, seen = [], set()
        covered: set[str] = set()
        bodies: list[str] = []
        chunks = {c.chunk_id: c for c in run.chunks}
        examined: set[str] = set()
        sibling_parents: set[str] = set()

        def disclosure(parent):
            return allowed(
                run.metadata[parent],
                request,
                intent,
                promotion_reviewed=(
                    intent.topic == "promotion_guidance"
                    and run.promotion_calendar.permits_guidance(parent, request.call_date)
                ),
            )

        def select(hit, origin):
            if (
                hit["chunk_id"] in examined
                or len(examined) >= config.service.expanded_candidate_count
            ):
                return
            examined.add(hit["chunk_id"])
            row = rows[hit["chunk_id"]]
            parent = row["parent_chunk_id"]
            metadata = run.metadata[parent]
            why = disclosure(parent)
            if why:
                trace["filtered"].append({"chunk_id": row["chunk_id"], "code": why})
                return
            if metadata.family not in intent.families or parent in seen:
                return
            body = subject_body(request.query_redacted, chunks[row["chunk_id"]].body, intent)
            scoped_body = run.projections[parent].heading + body
            claims = covered_facets(body, intent)
            recommended = []
            if intent.topic in {"room", "water_choice"} and "|" in body:
                recommended = recommendation_rows(request.query_redacted, body, intent)
                if intent.topic == "room" and not recommended:
                    claims.discard("room_capacity")
                    sibling_parents.add(parent)
                if intent.topic == "water_choice":
                    claims -= {"power", "water_constraints"}
                    if recommended:
                        claims |= set(intent.facets) & {"power", "water_constraints"}
            table = None
            if intent.topic == "specifications" and "|" in body:
                table = table_claims(request.query_redacted, body, intent.facets)
                if table is not None:
                    claims = set(table["cells"])
                    # Scope is the selected row and requested columns, never
                    # another product's cells elsewhere in the same chunk.
                    scoped_body = (
                        table["sku"]
                        + " "
                        + " ".join(
                            cell["header"] + " " + cell["value"] for cell in table["cells"].values()
                        )
                    )
                else:
                    sibling_parents.add(parent)
            if not claims - covered or len(accepted) >= request.top_k:
                return
            if (
                guidance is None
                and set(intent.facets) <= claims
                and not scope_supported(request.query_redacted, scoped_body, intent)
            ):
                trace["filtered"].append(
                    {"chunk_id": row["chunk_id"], "code": "scope_not_supported"}
                )
                return
            # No arbitrary public flag or SafeEvidence from caller is accepted.
            evidence = run.demo(parent)["evidence"]
            item = next(e for e in evidence if e["chunk_id"] == row["chunk_id"])
            if not boundary_safe(item["text"]):
                trace["filtered"].append({"chunk_id": row["chunk_id"], "code": "unsafe_content"})
                return
            accepted.append(SafeEvidence.model_validate(item))
            if recommended:
                trace["recommendation_witnesses"].append(
                    {"chunk_id": row["chunk_id"], "rows": recommended, "body_hash": digest(body)}
                )
            if table is not None:
                trace["table_witnesses"].append({"chunk_id": row["chunk_id"], **table})
            seen.add(parent)
            covered.update(claims)
            bodies.append(scoped_body)
            trace["claim_witnesses"].append(
                {
                    "chunk_id": row["chunk_id"],
                    "claims": sorted(claims),
                    "body_hash": digest(body),
                    "subject_bound": body != chunks[row["chunk_id"]].body,
                }
            )
            trace["expansions"].append({"chunk_id": row["chunk_id"], "origin": origin})

        first = config.retrieval.candidate_count
        for hit in audit[:first]:
            select(hit, "initial_candidates")
        # BM25's original audit contains one child per parent. A nonmatching table
        # row must not hide its siblings. Expand only the same source-bound parent
        # from the verified compiler manifest, within the existing total budget.
        # Never insert synthetic scores/ranks or new hits into the original audit.
        if not set(intent.facets) <= covered:
            for parent in sorted(sibling_parents):
                for child in run.chunks:
                    if child.parent_chunk_id == parent and parent not in seen:
                        select({"chunk_id": child.chunk_id}, "source_parent_child")
        if not set(intent.facets) <= covered:
            for hit in audit[first : config.service.expanded_candidate_count]:
                select(hit, "supplement_after_policy_filter")
                if set(intent.facets) <= covered:
                    break
        trace["candidate_inspected_count"] = len(examined)
        trace["candidate_inspected_ids"] = sorted(examined)
        trace["covered_claims"] = sorted(covered)
        if guidance is None and (
            not intent.facets
            or not set(intent.facets) <= covered
            or not scope_supported(request.query_redacted, "\n".join(bodies), intent)
        ):
            trace["evidence_complete"] = False
            trace["coverage_failure"] = (
                "claim_missing" if not set(intent.facets) <= covered else "scope_not_supported"
            )
            return result_for(
                request,
                version,
                "abstain",
                "Chưa có đủ bằng chứng trực tiếp cho mọi ý hỏi sau kiểm tra nguồn và phiên bản.",
                warnings=["EVIDENCE_INSUFFICIENT"],
            ), trace
        # Retain only candidates adding a required claim, then reserve slots for
        # every source-linked dependency. Audit remains the retriever's ranking.
        seen = {e.chunk_id.split("#", 1)[0] for e in accepted}
        for primary in list(dict.fromkeys(e.chunk_id.split("#", 1)[0] for e in accepted)):
            related = run.metadata[primary].related_parents
            for parent in related:
                if parent in seen or disclosure(parent):
                    continue
                related_evidence = run.demo(parent)["evidence"] or []
                if len(related_evidence) > 1:
                    trace["filtered"].append(
                        {"parent_chunk_id": parent, "code": "RELATED_PARENT_CONTEXT_INCOMPLETE"}
                    )
                    continue
                for item in related_evidence:
                    if len(accepted) >= request.top_k:
                        break
                    if boundary_safe(item["text"]):
                        accepted.append(SafeEvidence.model_validate(item))
                        trace["expansions"].append(
                            {
                                "chunk_id": item["chunk_id"],
                                "origin": "source_metadata_relation",
                                "from_parent": primary,
                            }
                        )
                        # One child per related parent; never spend all parent
                        # slots on children of a single long related section.
                        break
                seen.add(parent)
            required_related = [p for p in related if disclosure(p) is None]
            if any(
                p not in {e.chunk_id.split("#", 1)[0] for e in accepted} for p in required_related
            ):
                trace["evidence_complete"] = False
                return result_for(
                    request,
                    version,
                    "abstain",
                    "Ngân sách bằng chứng chưa đủ chứa chính sách và ngoại lệ liên quan.",
                    warnings=["EVIDENCE_BUDGET_INSUFFICIENT"],
                ), trace
        run.verify_sources()  # TOCTOU guard before exporting any text.
        if code_hashes() != self._code_identity:
            raise CorpusError("SERVICE_PROCESS_RESTART_REQUIRED")
        if not accepted:
            trace["evidence_complete"] = False
            if early:
                return result_for(request, version, early[0], early[1], early[2], early[3]), trace
            return result_for(
                request,
                version,
                "abstain",
                "Chưa có đủ bằng chứng trực tiếp sau kiểm tra nguồn và phiên bản.",
                warnings=["EVIDENCE_INSUFFICIENT"],
            ), trace
        if early:
            trace["evidence_complete"] = False
            trace["guidance_complete"] = set(intent.facets) <= covered
            trace["all_query_claims_proven"] = False
            warnings = [*early[3], "CONDITIONAL_GUIDANCE_ONLY", "QUERY_CLAIMS_NOT_FULLY_VERIFIED"]
            if not trace["guidance_complete"]:
                warnings.append("GUIDANCE_PARTIAL")
            if intent.topic == "promotion_guidance":
                warnings.extend(["PROMOTION_GUIDANCE_NOT_ELIGIBILITY", "QUOTE_DATE_NOT_ORDER_DATE"])
            if intent.topic == "room":
                warnings.append("CATALOG_ROOM_AREA_REQUIRES_VERIFICATION")
                if "cadr_formula" in intent.facets and not re.search(
                    r"tran\s*\d+(?:[.,]\d+)?\s*m(?![²2])", fold(request.query_redacted)
                ):
                    warnings.append("ROOM_HEIGHT_REQUIRED_FOR_CADR")
            return result_for(
                request, version, early[0], early[1], early[2], warnings, accepted
            ), trace
        trace["evidence_complete"] = True
        warnings = ["SERVICE_EVIDENCE_ONLY_NO_GENERATED_ANSWER"]
        reason = (
            "Có bằng chứng chính sách phù hợp cho phạm vi câu hỏi; "
            "không xác nhận thao tác đơn hàng."
        )
        tools = []
        decision = "answerable"
        if intent.topic == "room":
            decision = "needs_clarification"
            tools = ["catalog.search"]
            reason = "Cần đối chiếu diện tích phù hợp trong catalog trước khi chọn mẫu máy."
            warnings.append("CATALOG_ROOM_AREA_REQUIRES_VERIFICATION")
        if intent.topic == "water_choice":
            decision, tools = "needs_clarification", ["catalog.search"]
            reason = (
                "Có bằng chứng cùng hàng về điều kiện sử dụng; "
                "cần xác minh SKU và nguồn nước trước khi chọn sản phẩm."
            )
            warnings.append("RECOMMENDATION_REQUIRES_CATALOG_VERIFICATION")
        if intent.topic in {"room", "water_choice"}:
            trace["evidence_complete"] = False
            trace["guidance_complete"] = True
            trace["all_query_claims_proven"] = False
            trace["evidence_role"] = "candidate_constraints_not_final_recommendation"
            warnings.append("QUERY_CLAIMS_NOT_FULLY_VERIFIED")
        if (
            intent.topic == "room"
            and "cadr_formula" in intent.facets
            and not re.search(r"tran\s*\d+(?:[.,]\d+)?\s*m(?![²2])", fold(request.query_redacted))
        ):
            decision = "needs_clarification"
            reason = "Cần chiều cao trần để xác định thể tích và CADR; không mặc định trần 2,7 m."
            warnings.append("ROOM_HEIGHT_REQUIRED_FOR_CADR")
        if intent.topic == "specifications" and any("|" in b for b in bodies):
            decision = "needs_clarification"
            tools = ["catalog.search"]
            reason = "Cần đối chiếu tên sản phẩm với SKU trong bảng trước khi kết luận thông số."
            warnings.append("TABLE_ENTITY_REQUIRES_CATALOG_BINDING")
            if (
                "sku_refs" in verified_fields
                and len(request.sku_refs) == 1
                and trace["table_witnesses"]
                and all(w["sku"] == request.sku_refs[0] for w in trace["table_witnesses"])
                and set(intent.facets) <= {f for w in trace["table_witnesses"] for f in w["cells"]}
            ):
                decision, tools = "answerable", []
                warnings.remove("TABLE_ENTITY_REQUIRES_CATALOG_BINDING")
                warnings.append("TABLE_ROW_AND_COLUMN_BOUND")
        if intent.specific_order:
            decision = "needs_clarification"
            tools = ["order.status"]
            reason = (
                "Đã chọn tài liệu theo ngày được cung cấp; "
                "cần xác minh dữ kiện đơn trước khi kết luận áp dụng."
            )
            if "order_created_on" in verified_fields:
                warnings.append("TOOL_ORDER_DATE_VERIFIED")
                if "received_on" not in verified_fields:
                    warnings.append("RECEIPT_SOURCE_UNAVAILABLE")
                    reason = (
                        "Ngày đơn đã được tra theo quyền truy cập; "
                        "thiếu ngày ký nhận có nguồn để kết luận thời hạn."
                    )
                else:
                    warnings.append("VERIFIED_CONTEXT_POLICY_GUIDANCE_ONLY")
                    reason = (
                        "Có dữ kiện có nguồn và chính sách; "
                        "chưa xác nhận điều kiện hàng hoặc thao tác nghiệp vụ."
                    )
            else:
                warnings.append("CALLER_DATES_UNVERIFIED_CONTRACT_1_0")
            warnings.append(f"SUPPLIED_ORDER_CREATED_ON={request.order_created_on}")
            if request.received_on:
                trace["receipt_age_days"] = (request.call_date - request.received_on).days
                warnings.append("RECEIPT_DATE_DETERMINES_WINDOW_NOT_ORDER_DATE")
                warnings.append(
                    f"SUPPLIED_RECEIVED_ON={request.received_on};CALL_DATE={request.call_date}"
                )
        if intent.topic == "warranty":
            tools.append("catalog.search")
            decision = "needs_clarification"
            warnings.append("CATALOG_WARRANTY_PRIORITY_REQUIRES_VERIFICATION")
            exceptions = run.metadata[accepted[0].chunk_id.split("#", 1)[0]].order_exceptions
            day = request.order_created_on if intent.specific_order else request.call_date
            trace["order_exceptions"] = [
                {"scope": e.scope, "field": e.field, "value": e.value, "unit": e.unit}
                for e in exceptions
                if day is not None
                and any(
                    re.search(r"\b" + re.escape(fold(name)) + r"\b", fold(request.query_redacted))
                    for name in re.findall(r"[A-Z][A-Za-z]{2,}", e.scope)
                )
                and (not e.order_from or day.isoformat() >= e.order_from)
                and (not e.order_until or day.isoformat() < e.order_until)
            ]
            if trace["order_exceptions"]:
                warnings.append("SOURCE_CHANGELOG_ORDER_EXCEPTION_MUST_BE_APPLIED")
        # BTC Q&A question 9 permits either exact-boundary convention for scoring.
        # This does not turn conflicting source wording into a verified quote.
        # The reference tool remains transaction authority; do not claim COD
        # eligibility or force a human handoff solely for this accepted boundary.
        if intent.topic == "payment" and set(intent.facets) & {"cod", "cod_limit", "cod_fee"}:
            decision, tools = "needs_clarification", ["pricing.get_quote"]
            reason = "Cần công cụ báo giá xác minh điều kiện COD trước khi chốt giao dịch."
            warnings.append("COD_TRANSACTION_REQUIRES_TOOL")
        return result_for(request, version, decision, reason, tools, warnings, accepted), trace


def _worker(pipe, dsn, config_data, context_key):
    try:
        config = RagConfig.model_validate(config_data)
        repository = RagRepository(dsn, config)
        from src.rag.embeddings import LocalEmbedder
        from src.rag.retrieval import DenseRetriever

        engine = SearchEngine(
            repository, DryRun(config), DenseRetriever(repository, LocalEmbedder(config))
        )
        while True:
            payload = pipe.recv()
            if payload is None:
                return
            try:
                request = KnowledgeRequest.model_validate(payload["request"])
                from src.rag.trust import verify

                fields = (
                    verify(context_key, request, payload["attestation"])
                    if payload["attestation"]
                    else frozenset()
                )
                result, trace = engine.search(request, verified_fields=fields)
                pipe.send({"result": result.model_dump(mode="json"), "trace": trace})
            except Exception as exc:
                pipe.send({"error": error_code(exc)})
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        pipe.send({"error": error_code(exc)})
    finally:
        pipe.close()


def error_code(exc):
    # Allowlist, never exception text/SQL/DSN/provider output in trace or result.
    import psycopg

    if isinstance(exc, psycopg.errors.QueryCanceled):
        return "DATABASE_STATEMENT_TIMEOUT"
    if isinstance(exc, psycopg.OperationalError):
        return "DATABASE_CONNECTION_ERROR"
    if isinstance(exc, psycopg.Error):
        return "DATABASE_ERROR"
    if isinstance(exc, CorpusError):
        if str(exc) in {
            "SERVICE_CONTEXT_INVALID",
            "SERVICE_CONTEXT_REPLAY",
            "SERVICE_REINGEST_REQUIRED",
            "SERVICE_PROCESS_RESTART_REQUIRED",
            "SERVICE_SOURCE_SNAPSHOT_MISMATCH",
            "SERVICE_RANKING_VERSION_MISMATCH",
            "SERVICE_FORGED_CANDIDATE",
            "DENSE_NOT_READY",
            "EMBEDDING_SPACE_MISMATCH",
            "PINNED_MODEL_CACHE_MISSING",
        }:
            return str(exc)
        if "MODEL" in str(exc) or "EMBEDDING" in str(exc):
            return "MODEL_INTEGRITY_ERROR"
        if "TOKENIZER" in str(exc) or "CACHE" in str(exc):
            return "MODEL_CACHE_ERROR"
        return "SOURCE_OR_MODEL_INTEGRITY_ERROR"
    return "DATABASE_OR_MODEL_ERROR"


class KnowledgeService:
    def __init__(self, config: RagConfig | None = None, *, dsn: str | None = None):
        self.config = config or load_config()
        self.dsn = dsn if dsn is not None else database_url(self.config)
        self.last_trace: dict = {}
        self._lock = threading.Lock()
        self._process = self._pipe = None
        self._context_key = secrets.token_bytes(32)
        self._used_contexts: set[str] = set()

    def _stop(self):
        if self._process is not None:
            if self._process.is_alive():
                self._process.terminate()
            self._process.join(timeout=1)
            if self._process.is_alive():
                self._process.kill()
                self._process.join(timeout=1)
            self._process.close()
            self._process = None
        if self._pipe is not None:
            self._pipe.close()
            self._pipe = None

    def context_broker(self, tools, **kwargs):
        from src.agent.knowledge import ContextBroker

        return ContextBroker(self, tools, self._context_key, **kwargs)

    def search(self, request: KnowledgeRequest) -> KnowledgeResult:
        return self.search_attested(request, None)

    def search_attested(self, request: KnowledgeRequest, attestation) -> KnowledgeResult:
        started = monotonic()
        # Even model_construct/model_copy callers must revalidate all input fields.
        request = KnowledgeRequest.model_validate(request.model_dump())
        if not boundary_safe(request.request_id):
            # request_id is echoed by the contract. Reject unsafe metadata with
            # a constant error instead of reflecting it in an abstain envelope.
            self.last_trace = {"status": "input_rejected", "code": "UNSAFE_REQUEST_METADATA"}
            raise CorpusError("UNSAFE_REQUEST_METADATA")
        if (
            len(request.query_redacted) > 8000
            or len(request.request_id) > 200
            or len(request.sku_refs) > 50
            or any(len(s) > 100 for s in request.sku_refs)
        ) or not all(
            boundary_safe(s)
            for s in [request.request_id, request.query_redacted, *request.sku_refs]
        ):
            self.last_trace = {"status": "input_rejected", "code": "INPUT_UNSAFE"}
            return result_for(
                request,
                "unavailable",
                "abstain",
                "Yêu cầu chưa qua kiểm tra an toàn nội dung.",
                warnings=["INPUT_UNSAFE"],
            )
        deadline = started + self.config.service.deadline_ms / 1000
        acquired = self._lock.acquire(timeout=max(0, deadline - monotonic()))
        message: dict[str, Any]
        try:
            if not acquired:
                message = {"error": "SERVICE_BUSY_TIMEOUT"}
            else:
                if attestation is not None:
                    from src.rag.trust import verify

                    verify(self._context_key, request, attestation)
                    context_id = digest(attestation)
                    if context_id in self._used_contexts:
                        raise CorpusError("SERVICE_CONTEXT_REPLAY")
                    self._used_contexts.add(context_id)
                if self._process is None:
                    ctx = mp.get_context("spawn")
                    self._pipe, child = ctx.Pipe()
                    self._process = ctx.Process(
                        target=_worker,
                        args=(child, self.dsn, self.config.model_dump(), self._context_key),
                        daemon=True,
                    )
                    self._process.start()
                    child.close()
                assert self._pipe is not None
                self._pipe.send({"request": request.model_dump(), "attestation": attestation})
                if self._pipe.poll(max(0, deadline - monotonic())):
                    message = self._pipe.recv()
                else:
                    message = {"error": "SERVICE_DEADLINE_EXCEEDED"}
                if monotonic() > deadline:
                    message = {"error": "SERVICE_DEADLINE_EXCEEDED"}
            if "error" in message:
                code = message["error"]
                if acquired:
                    self._stop()
                self.last_trace = {
                    "schema_version": "rag-service-trace/1",
                    "status": "operational_error",
                    "error_code": code,
                    "mode": self.config.service.mode,
                    "config_hash": self.config.config_hash,
                    "deadline_ms": self.config.service.deadline_ms,
                    "answer_generated": False,
                }
                result = result_for(
                    request,
                    "unavailable",
                    "abstain",
                    "Dịch vụ tri thức chưa sẵn sàng; cần thử lại hoặc chuyển hỗ trợ.",
                    warnings=["OPERATIONAL_ERROR", code],
                )
            else:
                result = KnowledgeResult.model_validate(message["result"])
                self.last_trace = message["trace"]
            result.latency_ms = round((monotonic() - started) * 1000)
            return result
        except CorpusError as exc:
            self._stop()
            code = error_code(exc)
            self.last_trace = {"status": "operational_error", "error_code": code}
            result = result_for(
                request,
                "unavailable",
                "abstain",
                "Ngữ cảnh chưa được xác minh hoặc đã sử dụng; không thể kết luận nghiệp vụ.",
                warnings=["OPERATIONAL_ERROR", code],
            )
            result.latency_ms = round((monotonic() - started) * 1000)
            return result
        except (EOFError, OSError):
            self._stop()
            self.last_trace = {"status": "operational_error", "error_code": "SERVICE_WORKER_ERROR"}
            result = result_for(
                request,
                "unavailable",
                "abstain",
                "Dịch vụ tri thức chưa sẵn sàng; cần thử lại hoặc chuyển hỗ trợ.",
                warnings=["OPERATIONAL_ERROR", "SERVICE_WORKER_ERROR"],
            )
            result.latency_ms = round((monotonic() - started) * 1000)
            return result
        finally:
            if acquired:
                self._lock.release()

    def close(self):
        with self._lock:
            self._stop()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
