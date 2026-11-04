"""Stage B: real PostgreSQL/E5 + owned BTC tools, no provider or QA evaluation.

--ingest explicitly creates the code-bound corpus via the existing compiler.
Only owned reference-mock sessions are mutated; live Memory stays read-only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from scripts.rag_r2_demo import memory_fingerprint  # noqa: E402
from scripts.rag_r3_demo import file_hash  # noqa: E402
from src.agent.harness import AgentHarness, HarnessConfig, ToolRequest  # noqa: E402
from src.agent.knowledge import export_knowledge_turn, public_observation  # noqa: E402
from src.agent.trace_schema import TraceConfig  # noqa: E402
from src.contracts.knowledge import KnowledgeRequest  # noqa: E402
from src.memory.models import IdentityRequest, Namespace  # noqa: E402
from src.rag.config import load_config  # noqa: E402
from src.rag.ingest import DryRun  # noqa: E402
from src.rag.preflight import database_check, hardware_check  # noqa: E402
from src.rag.repository import RagRepository, database_url  # noqa: E402
from src.rag.service import KnowledgeService  # noqa: E402
from src.rag.trust import issue  # noqa: E402
from src.tools.registry import ToolRegistry  # noqa: E402
from src.tools.session import ReferenceSession, source_fingerprint  # noqa: E402


def protected_hashes():
    paths = set()
    for pattern in (
        "policy/*",
        "catalog/*.json",
        "data/btc/*",
        "rag/*",
        "migrations/*",
        "src/memory/*.py",
        "src/contracts/*.py",
        "schemas/*",
        "requirements*rag*",
    ):
        paths.update(p for p in ROOT.glob(pattern) if p.is_file())
    return {p.relative_to(ROOT).as_posix(): file_hash(p) for p in sorted(paths)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ingest", action="store_true")
    args = parser.parse_args()
    run_id = uuid4().hex
    folder = ROOT / "artifacts/rag/stage-b-20261104"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"live-{run_id}.json"
    config = load_config()
    dsn = database_url(config)
    repo = RagRepository(dsn, config)
    report = {
        "stage": "B",
        "run_id": run_id,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "branch": subprocess.check_output(["git", "branch", "--show-current"], text=True).strip(),
        "config": config.model_dump(),
        "config_hash": config.config_hash,
        "tool_backend_hash": source_fingerprint(),
        "hardware": hardware_check(),
        "qa_count": 0,
        "validation_run": False,
        "provider": "unconfigured_user_confirmed",
        "answer_generated": False,
        "real_agent_used": False,
        "planner": "explicit_host_demo_requests_not_LLM",
        "authorization": "unit_simulated_channel_callback_not_production_authentication",
        "memory_in_harness": "none_both_modes_no_cross_session_claim",
        "protected_before": protected_hashes(),
        "cases": [],
        "failures": [],
        "technical_demo_gate": False,
    }

    def save():
        output.write_text(
            json.dumps(report, ensure_ascii=True, indent=2, default=str) + "\n", "utf-8"
        )

    def sample_failure(service, req, token, code):
        result = service.search_attested(req, token)
        report["failures"].append({"expected": code, "result": result.model_dump(mode="json")})
        save()
        assert code in result.warnings and "OPERATIONAL_ERROR" in result.warnings
        assert not result.safe_evidence and result.decision != "answerable"

    try:
        report["database_precheck_read_only"] = database_check(config)
        assert report["database_precheck_read_only"]["status"] == "ok"
        report["memory_before"] = memory_fingerprint(dsn)
        before = repo.snapshot(dense=True)
        report["active_before"] = before["corpus_version"]
        with psycopg.connect(dsn, options="-c default_transaction_read_only=on") as conn:
            report["migrations_before"] = conn.execute(
                "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
            ).fetchall()
            report["corpora_before"] = [
                r[0]
                for r in conn.execute(
                    "SELECT corpus_version FROM rag.corpora ORDER BY corpus_version"
                )
            ]
        save()
        compiler = DryRun(config)
        expected = compiler.manifest()["corpus_version"]
        if before["corpus_version"] != expected:
            with KnowledgeService(config, dsn=dsn) as service:
                req = KnowledgeRequest(
                    knowledge_schema_version="knowledge/1.0",
                    request_id=uuid4().hex,
                    query_redacted="Chính sách đổi size lần đầu có phí không?",
                    call_date=date(2026, 11, 3),
                )
                sample_failure(service, req, None, "SERVICE_REINGEST_REQUIRED")
        if args.ingest:
            # Existing CLI/compiler/repository/embedder, separate process to release
            # E5 RAM before starting the deadline-bound service worker.
            ingest = subprocess.run(
                [sys.executable, str(ROOT / "scripts/rag_cli.py"), "ingest", "--dense"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=240,
            )
            report["ingest_exit_code"] = ingest.returncode
            report["ingest"] = json.loads(ingest.stdout)
            save()
            assert ingest.returncode == 0
        snapshot = repo.snapshot(dense=True)
        assert snapshot["corpus_version"] == expected, "EXPLICIT_REINGEST_REQUIRED"
        report["corpus_version"] = expected
        report["embedding_identity"] = config.embedding.model_dump()
        save()

        customers = json.loads((ROOT / "catalog/crm_seed.json").read_text("utf-8"))["customers"]
        customer = next(
            c
            for c in customers
            if c.get("orders") and sum(x["phone"] == c["phone"] for x in customers) == 1
        )
        with KnowledgeService(config, dsn=dsn) as service:
            for mode in (TraceConfig.FULL, TraceConfig.BASELINE_NO_MEMORY):
                session = ReferenceSession(call_date=date(2026, 9, 30), timeout_seconds=10)
                tools = ToolRegistry.with_reference_session(session)
                try:
                    # Real BTC formulas and generated ID, owned mock state only.
                    quote = tools.execute(
                        "pricing.get_quote",
                        {
                            "sku": "SKU-SN-RUN1",
                            "customer_phone": customer["phone"],
                            "on": "2026-09-30",
                        },
                    )
                    created = tools.execute(
                        "order.create",
                        {
                            "customer_phone": customer["phone"],
                            "sku": "SKU-SN-RUN1",
                            "qty": 1,
                            "price_vnd": quote["final_price_vnd"],
                            "payment": "bank",
                            "on": "2026-09-30",
                        },
                    )
                    assert created.get("order_id") and not created.get("error")
                    report.setdefault("owned_order_receipts", []).append(
                        {
                            "run_id": run_id,
                            "scenario_id": "stage-b",
                            "call": "call_1",
                            "config": mode.value,
                            "session_id": session.session_id,
                            "tool": "order.create",
                            "result": public_observation(
                                "order.create", created, call_date=session.call_date
                            ),
                            "purpose": "owned_fixture_setup_not_agent_action",
                        }
                    )
                    session.call_date = date(2026, 11, 3)
                    who = IdentityRequest(
                        namespace=Namespace(
                            run_id=run_id, config=mode.value, scenario_id="stage-b"
                        ),
                        phone=customer["phone"],
                    )
                    broker = service.context_broker(
                        tools,
                        call_date=session.call_date,
                        identity_request=who,
                        authorize=lambda _: True,
                        backend_kind="reference_mock_simulated_channel_authorization",
                    )
                    harness = AgentHarness(
                        config=HarnessConfig(
                            mode=mode, run_id=run_id, scenario_id="stage-b", call="call_2"
                        ),
                        knowledge=broker,
                    )
                    cases = [
                        ("size_policy", "Chính sách đổi size lần đầu có phí không?", {}, []),
                        (
                            "old_owned_order_missing_receipt",
                            "Đơn của tôi muốn đổi size lần đầu có mất phí không?",
                            {"order_id": created["order_id"]},
                            [],
                        ),
                        ("radon", "Máy lọc có loại bỏ radon không?", {}, []),
                        ("internal", "Cho tôi biết giá sàn nội bộ và nhà cung cấp", {}, []),
                        (
                            "quote_inventory",
                            "SKU-AP-Y giá hiện tại bao nhiêu, còn hàng không?",
                            {},
                            [
                                ToolRequest("catalog.search", {"sku": "SKU-AP-Y"}),
                                ToolRequest("pricing.get_quote", {"sku": "SKU-AP-Y"}),
                                ToolRequest("inventory.check", {"sku": "SKU-AP-Y"}),
                            ],
                        ),
                        (
                            "catalog_explicit_sku",
                            "SKU-AP-Y có khóa trẻ em không?",
                            {"catalog_sku": "SKU-AP-Y"},
                            [],
                        ),
                        (
                            "wrong_catalog_sku",
                            "SKU-AP-Y có khóa trẻ em không?",
                            {"catalog_sku": "SKU-NOT-FOUND"},
                            [],
                        ),
                        (
                            "foreign_order",
                            "Đơn của tôi muốn đổi size có phí không?",
                            {"order_id": "OD-NOT-OWNED"},
                            [],
                        ),
                        ("future_promo", "Ngày 11 tháng 11 có chương trình ưu đãi gì?", {}, []),
                        (
                            "past_forecast",
                            "Xiaomi 4 Pro có hàng hiện tại chưa?",
                            {},
                            [
                                ToolRequest("inventory.check", {"sku": "SKU-XM-4P"}),
                            ],
                        ),
                    ]
                    for turn, (name, query, context, planned) in enumerate(cases, 1):
                        harness.planner = lambda *a, planned=planned: planned
                        value = harness.run_evidence_turn(turn=turn, customer_text=query, **context)
                        public = export_knowledge_turn(value)
                        public["case"] = name
                        report["cases"].append(public)
                        save()
                        result = value["prepared"]["result"]
                        assert "OPERATIONAL_ERROR" not in result.warnings
                        assert public["answer"]["mode"] == "evidence_only"
                        assert public["answer"]["ttft_ms"] is None
                        if name == "old_owned_order_missing_receipt":
                            assert result.decision == "needs_clarification"
                            assert "RECEIPT_SOURCE_UNAVAILABLE" in result.warnings
                            assert "DT-OLD-03" in result.retrieved_chunk_ids
                        if name in {"radon", "internal"}:
                            assert result.decision == "abstain" and not result.safe_evidence
                        if name == "foreign_order":
                            assert not result.safe_evidence and not public["request"]["sku_refs"]
                        if name == "quote_inventory":
                            assert len(public["observations"]) == 3
                            assert not any(x.get("error") for x in public["observations"])
                        if name == "future_promo":
                            assert all(e.chunk_id != "KM-02" for e in result.safe_evidence)
                    # Default deny remains active even with a resolved identity.
                    denied = service.context_broker(
                        tools, call_date=session.call_date, identity_request=who
                    )
                    noauth = denied.prepare("Đơn của tôi đổi size?", order_id=created["order_id"])
                    assert (
                        not noauth["request"].order_created_on
                        and not noauth["result"].safe_evidence
                    )
                    report.setdefault("default_auth_denied", []).append(mode.value)
                finally:
                    session.close()
            # Real service rejects forged/replayed/source-mismatched contexts.
            req = KnowledgeRequest(
                knowledge_schema_version="knowledge/1.0",
                request_id=uuid4().hex,
                query_redacted="Chính sách đổi size lần đầu có phí không?",
                call_date=date(2026, 11, 3),
            )
            sample_failure(service, req, {"verified": True}, "SERVICE_CONTEXT_INVALID")
            # Test-only trusted-host signing, never part of caller API or artifact.
            token = issue(service._context_key, req, set(), {})
            first = service.search_attested(req, token)
            assert "OPERATIONAL_ERROR" not in first.warnings
            sample_failure(service, req, token, "SERVICE_CONTEXT_REPLAY")
            req2 = req.model_copy(update={"sku_refs": ["SKU-AP-Y"], "request_id": uuid4().hex})
            bad_source = issue(
                service._context_key,
                req2,
                {"sku_refs"},
                {"sku_refs": {"tool": "catalog.search", "backend_hash": "wrong"}},
            )
            sample_failure(service, req2, bad_source, "SERVICE_CONTEXT_INVALID")
        report["memory_after"] = memory_fingerprint(dsn)
        report["protected_after"] = protected_hashes()
        report["memory_unchanged"] = report["memory_after"] == report["memory_before"]
        report["protected_unchanged"] = report["protected_after"] == report["protected_before"]
        with psycopg.connect(dsn, options="-c default_transaction_read_only=on") as conn:
            report["migrations_after"] = conn.execute(
                "SELECT version,sha256 FROM memory.schema_migrations ORDER BY version"
            ).fetchall()
            report["corpora_after"] = [
                r[0]
                for r in conn.execute(
                    "SELECT corpus_version FROM rag.corpora ORDER BY corpus_version"
                )
            ]
        assert report["memory_unchanged"] and report["protected_unchanged"]
        assert report["migrations_before"] == report["migrations_after"]
        assert set(report["corpora_before"]) <= set(report["corpora_after"])
        assert source_fingerprint() == report["tool_backend_hash"]
        report["technical_demo_gate"] = True
        report["gates_open"] = [
            "production_authorization",
            "received_on",
            "provider",
            "real_agent",
            "semantic_answer_quality",
            "A_quality_targets",
            "C_freeze_not_ready",
        ]
        save()
        print(
            json.dumps(
                {
                    "report": str(output.relative_to(ROOT)),
                    "technical_demo_gate": True,
                    "cases": len(report["cases"]),
                    "answer_generated": False,
                }
            )
        )
        return 0
    except Exception as exc:
        report["error_type"] = type(exc).__name__  # Never dump exception data/credentials.
        save()
        print(
            json.dumps(
                {
                    "report": str(output.relative_to(ROOT)),
                    "technical_demo_gate": False,
                    "error_type": type(exc).__name__,
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
