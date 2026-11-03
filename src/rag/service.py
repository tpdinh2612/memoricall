"""KnowledgeRequest -> KnowledgeResult with source verification and a hard deadline.

The production worker owns the existing compiler/repository/retriever/embedder.
It is persistent (model/input cache reused) and terminated on timeout. No external
provider is called. The synchronous engine is exposed for deterministic unit tests.
"""

from __future__ import annotations

import multiprocessing as mp
import threading
from time import monotonic
from typing import Any

from src.contracts.knowledge import KnowledgeRequest, KnowledgeResult, SafeEvidence
from src.rag.config import RagConfig, load_config
from src.rag.ingest import DryRun
from src.rag.models import CorpusError
from src.rag.policy import (
    allowed,
    boundary_safe,
    classify,
    covers,
    initial_decision,
    scope_supported,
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

    def search(self, request: KnowledgeRequest):
        config, run = self.config, self.compiler
        # Recompute projections/content/manifest using the SAME compiler as ingest.
        # Equality includes version, code/config, source bytes, metadata and input hashes.
        expected = run.database_snapshot()
        snapshot = self.repository.snapshot(dense=config.service.mode == "dense")
        if snapshot["corpus_version"] != expected["corpus_version"]:
            raise CorpusError("SERVICE_REINGEST_REQUIRED")
        if any(snapshot[k] != expected[k] for k in ("manifest", "chunks", "documents")):
            raise CorpusError("SERVICE_SOURCE_SNAPSHOT_MISMATCH")
        version = snapshot["corpus_version"]
        if config.service.mode == "dense":
            assert self.retriever is not None
            ranking = self.retriever.search(request.query_redacted, 10, version=version)
            audit = ranking["child_hits"]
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
            "corpus_version": version,
            "space_id": config.embedding.space_id if config.service.mode == "dense" else None,
            "candidate_budget": config.retrieval.candidate_count,
            "expanded_candidate_budget": config.service.expanded_candidate_count,
            "deadline_ms": config.service.deadline_ms,
            "ranking": audit,
            "filtered": [],
            "expansions": [],
            "answer_generated": False,
            "external_provider_used": False,
            "qa_labels_used": False,
        }
        intent = classify(request)
        early = initial_decision(request, intent)
        if early:
            return result_for(request, version, early[0], early[1], early[2], early[3]), trace
        accepted, seen = [], set()
        chunks = {c.chunk_id: c for c in run.chunks}

        def select(hit, origin):
            row = rows[hit["chunk_id"]]
            parent = row["parent_chunk_id"]
            metadata = run.metadata[parent]
            why = allowed(metadata, request, intent)
            if why:
                trace["filtered"].append({"chunk_id": row["chunk_id"], "code": why})
                return
            if metadata.family not in intent.families or parent in seen:
                return
            if not covers(chunks[row["chunk_id"]].body, intent):
                return
            if not scope_supported(request.query_redacted, chunks[row["chunk_id"]].body):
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
            seen.add(parent)
            trace["expansions"].append({"chunk_id": row["chunk_id"], "origin": origin})

        first = config.retrieval.candidate_count
        for hit in audit[:first]:
            select(hit, "initial_candidates")
        if not accepted:
            for hit in audit[first : config.service.expanded_candidate_count]:
                select(hit, "supplement_after_policy_filter")
        # Reserve contract slots for source-linked dependencies, not unrelated hits.
        accepted = accepted[:1]
        if accepted:
            primary = accepted[0].chunk_id.split("#", 1)[0]
            related = run.metadata[primary].related_parents
            for parent in related:
                metadata = run.metadata[parent]
                if parent in seen or allowed(metadata, request, intent):
                    continue
                for item in run.demo(parent)["evidence"] or []:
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
                seen.add(parent)
            required_related = [
                p
                for p in related
                if run.metadata[p].family == "changelog"
                and allowed(run.metadata[p], request, intent) is None
            ]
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
        if not accepted:
            trace["evidence_complete"] = False
            return result_for(
                request,
                version,
                "abstain",
                "Chưa có đủ bằng chứng trực tiếp sau kiểm tra nguồn và phiên bản.",
                warnings=["EVIDENCE_INSUFFICIENT"],
            ), trace
        trace["evidence_complete"] = True
        warnings = ["SERVICE_EVIDENCE_ONLY_NO_GENERATED_ANSWER"]
        reason = (
            "Có bằng chứng chính sách phù hợp cho phạm vi câu hỏi; "
            "không xác nhận thao tác đơn hàng."
        )
        tools = []
        decision = "answerable"
        if intent.specific_order:
            decision = "needs_clarification"
            tools = ["order.status"]
            reason = (
                "Đã chọn tài liệu theo ngày được cung cấp; "
                "cần xác minh dữ kiện đơn trước khi kết luận áp dụng."
            )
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
                and (not e.order_from or day.isoformat() >= e.order_from)
                and (not e.order_until or day.isoformat() < e.order_until)
            ]
            if trace["order_exceptions"]:
                warnings.append("SOURCE_CHANGELOG_ORDER_EXCEPTION_MUST_BE_APPLIED")
        # Open COD boundary conflict cannot be adjudicated by this service.
        if intent.topic == "payment" and any(
            "cod_exact_limit_conflict_requires_review"
            in run.metadata[e.chunk_id.split("#", 1)[0]].temporal_rules
            for e in accepted
        ):
            decision, tools = "handoff_required", ["handoff.transfer"]
            reason = (
                "Nguồn có điều kiện cần người phụ trách xác minh; chưa đủ căn cứ chốt giao dịch."
            )
            warnings.append("SOURCE_CONFLICT_REQUIRES_REVIEW")
        return result_for(request, version, decision, reason, tools, warnings, accepted), trace


def _worker(pipe, dsn, config_data):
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
                request = KnowledgeRequest.model_validate(payload)
                result, trace = engine.search(request)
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
            "SERVICE_REINGEST_REQUIRED",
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

    def search(self, request: KnowledgeRequest) -> KnowledgeResult:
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
                if self._process is None:
                    ctx = mp.get_context("spawn")
                    self._pipe, child = ctx.Pipe()
                    self._process = ctx.Process(
                        target=_worker,
                        args=(child, self.dsn, self.config.model_dump()),
                        daemon=True,
                    )
                    self._process.start()
                    child.close()
                assert self._pipe is not None
                self._pipe.send(request.model_dump())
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
