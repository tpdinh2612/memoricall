"""RAG diagnostics, shared corpus compiler, transactional ingest and lexical search."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rag.config import load_config  # noqa: E402
from src.rag.preflight import (  # noqa: E402
    database_check,
    dependency_check,
    docker_check,
    hardware_check,
    model_cache_check,
)


def smoke_process(path: Path, timeout: int) -> dict:
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--config", str(path), "model-smoke"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
        return json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
        return {"status": "error", "error_type": type(exc).__name__}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/rag.toml")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="read-only DB/dependency/cache diagnostics")
    check.add_argument("--model-smoke", action="store_true", help="load cached real model in child")
    smoke = commands.add_parser("model-smoke", help="synthetic local embedding feasibility probe")
    smoke.add_argument(
        "--download", action="store_true", help="explicitly allow model cache download"
    )
    commands.add_parser("migrate", help="apply existing checksummed additive migration runner")
    search = commands.add_parser("search", help="R4 request JSON -> result and filtered model_view")
    search.add_argument("request", type=Path)
    search.add_argument("--audit", action="store_true", help="include local ID/hash/rank audit")
    verify = commands.add_parser(
        "verify-dense", help="read DB and recompute all vectors with real cached E5"
    )
    verify.add_argument("--corpus-version")
    verify.add_argument("--warm-query", help="also time three searches with the same loaded model")
    query = commands.add_parser("query", help="BM25 or exact cosine on PostgreSQL; no answers")
    query.add_argument("text")
    query.add_argument("--top-k", type=int, default=5)
    query.add_argument("--corpus-version", help="explicit immutable historical snapshot")
    query.add_argument("--mode", choices=("bm25", "dense"), default="bm25")
    query.add_argument("--space-id", help="dense space assertion; mismatch is an error")
    query.add_argument(
        "--show-text", action="store_true", help="local safe candidate text, before R4 policy"
    )
    ingest = commands.add_parser(
        "ingest", help="compile policy and activate PostgreSQL lexical corpus"
    )
    ingest.add_argument("--dry-run", action="store_true")
    ingest.add_argument(
        "--dense", action="store_true", help="real cached local E5 vectors, atomic activation"
    )
    ingest.add_argument(
        "--output", type=Path, help="safe manifest under artifacts/rag or reports/rag"
    )
    ingest.add_argument("--demo", help="include verified safe projection for one parent ID")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except Exception as exc:
        print(json.dumps({"status": "config_error", "error_type": type(exc).__name__}))
        return 2
    if args.command == "search":
        try:
            from src.contracts.knowledge import KnowledgeRequest
            from src.rag.service import KnowledgeService

            request = KnowledgeRequest.model_validate_json(args.request.read_text("utf-8"))
            with KnowledgeService(config) as service:
                result = service.search(request)
                report = {
                    "result": result.model_dump(mode="json"),
                    "model_view": result.model_view(),
                    "answer_generated": False,
                    "status": service.last_trace.get("status"),
                }
                if args.audit:
                    report["local_audit"] = service.last_trace
                print(json.dumps(report, ensure_ascii=True, indent=2))
                return 1 if "OPERATIONAL_ERROR" in result.warnings else 0
        except Exception:
            # Validation errors may contain input: never export raw exception details.
            print(json.dumps({"status": "error", "code": "INVALID_REQUEST_OR_SERVICE_CONFIG"}))
            return 2
    if args.command in ("migrate", "query", "verify-dense"):
        try:
            from src.rag.repository import RagRepository, database_url

            dsn = database_url(config)
            if args.command == "migrate":
                from src.memory.database import migrate

                migrate(dsn)
                report = {"status": "ok", "migration_runner": "src.memory.database.migrate"}
            elif args.command == "verify-dense":
                from src.rag.embeddings import LocalEmbedder
                from src.rag.retrieval import verify_model_roundtrip

                embedder = LocalEmbedder(config)
                repository = RagRepository(dsn, config)
                report = verify_model_roundtrip(repository, embedder, args.corpus_version)
                snapshot = repository.snapshot(args.corpus_version, dense=True)
                forwards = embedder.forward_inputs
                embedder.embed_inputs([snapshot["chunks"][0]["retrieval_text"]])
                report |= {
                    "backend": "real_local_e5_cpu",
                    "forward_inputs": embedder.forward_inputs,
                    "cache_hits": embedder.cache_hits,
                    "cache_reused_without_forward": forwards == embedder.forward_inputs,
                }
                if args.warm_query:
                    from src.rag.retrieval import DenseRetriever

                    retriever = DenseRetriever(repository, embedder)
                    report["warm_searches"] = [
                        retriever.search(args.warm_query, version=args.corpus_version)
                        for _ in range(3)
                    ]
                    report["query_cache_hits"] = embedder.cache_hits
                    report["total_forward_inputs"] = embedder.forward_inputs
            else:
                from src.rag.lexical import BM25Snapshot

                repository = RagRepository(dsn, config)
                if args.mode == "dense":
                    from src.rag.embeddings import LocalEmbedder
                    from src.rag.retrieval import DenseRetriever

                    report = DenseRetriever(repository, LocalEmbedder(config)).search(
                        args.text,
                        args.top_k,
                        version=args.corpus_version,
                        space_id=args.space_id,
                        show_text=args.show_text,
                    )
                else:
                    if args.space_id or args.show_text:
                        from src.rag.models import CorpusError

                        raise CorpusError("DENSE_OPTIONS_REQUIRE_DENSE_MODE")
                    snapshot = repository.snapshot(args.corpus_version)
                    report = BM25Snapshot(snapshot).search(args.text, args.top_k)
                    from src.rag.models import CorpusError

                    try:
                        repository.snapshot(snapshot["corpus_version"], dense=True)
                        report["dense_ready"] = True
                    except CorpusError as exc:
                        if str(exc) not in ("DENSE_NOT_READY", "DENSE_SCHEMA_NOT_MIGRATED"):
                            raise
            print(json.dumps(report, ensure_ascii=True, indent=2))
            return 0
        except Exception as exc:
            from src.rag.models import CorpusError

            print(
                json.dumps(
                    {
                        "stage": "R3",
                        "status": "error",
                        "code": str(exc) if isinstance(exc, CorpusError) else None,
                        "error_type": type(exc).__name__,
                    }
                )
            )
            return 1
    if args.command == "ingest":
        try:
            from src.rag.ingest import DryRun
            from src.rag.models import CorpusError

            if args.output and not any(
                args.output.resolve().is_relative_to(ROOT / base)
                for base in ("artifacts/rag", "reports/rag")
            ):
                raise CorpusError("OUTPUT_OUTSIDE_REPORT_DIRECTORIES")
            run = DryRun(config)
            report = run.manifest()
            if args.demo:
                report["demo"] = run.demo(args.demo)
            if not args.dry_run:
                from src.rag.repository import RagRepository, database_url

                if args.demo:
                    raise CorpusError("DEMO_REQUIRES_DRY_RUN")
                from src.rag.embeddings import LocalEmbedder

                report = RagRepository(database_url(config), config).ingest(
                    run, embedder=LocalEmbedder(config) if args.dense else None
                )
            encoded = json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(encoded, encoding="utf-8")
            print(encoded)
            return 0
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "stage": "R1" if args.dry_run else "R3" if args.dense else "R2",
                        "status": "error",
                        "code": str(exc) if isinstance(exc, CorpusError) else None,
                        "error_type": type(exc).__name__,
                        "raw_text_exported": False,
                    }
                )
            )
            return 1
    if args.command == "model-smoke":
        try:
            from src.rag.model_smoke import run_smoke

            report = run_smoke(config, download=args.download)
        except Exception as exc:
            report = {
                "status": "error",
                "error_type": type(exc).__name__,
                "hint": "Install RAG lock; explicitly download pinned model before offline check",
            }
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if report["status"] == "ok" else 1
    report = {
        "stage": "R0",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "config_hash": config.config_hash,
        "space_id": config.embedding.space_id,
        "dependencies": dependency_check(),
        "hardware": hardware_check(),
        "docker": docker_check(),
        "database": database_check(config),
        "model_cache": model_cache_check(config),
        "model": smoke_process(args.config, config.embedding.smoke_timeout_seconds)
        if args.model_smoke
        else {"status": "not_run", "hint": "Use check --model-smoke"},
        "answer_provider": {
            "status": "unconfigured",
            "owner": "Phung + Minh Anh",
            "blocks": "integrated_ready_R7",
        },
    }
    report["r0_live_ready"] = all(
        report[key]["status"] == "ok" for key in ("dependencies", "database", "model")
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["r0_live_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
