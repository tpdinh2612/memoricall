"""Real DB/E5 + pinned catalog resolution; no provider, labels or mutations."""

import json
import sys
from datetime import date
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rag_r2_demo import memory_fingerprint  # noqa: E402
from scripts.rag_stage_b_demo import protected_hashes  # noqa: E402
from src.agent.knowledge import export_knowledge_turn  # noqa: E402
from src.rag.config import load_config  # noqa: E402
from src.rag.repository import database_url  # noqa: E402
from src.rag.service import KnowledgeService  # noqa: E402
from src.tools.registry import ToolRegistry  # noqa: E402
from src.tools.session import ReferenceSession, source_fingerprint  # noqa: E402


def main():
    config = load_config()
    dsn = database_url(config)
    folder = ROOT / "artifacts/rag/improvement-20261104"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("catalog-live-" + uuid4().hex + ".json")
    report = {
        "qa_count": 0,
        "provider": None,
        "answer_generated": False,
        "config_hash": config.config_hash,
        "backend_hash": source_fingerprint(),
        "memory_before": memory_fingerprint(dsn),
        "protected_before": protected_hashes(),
        "cases": [],
        "technical_gate": False,
    }
    session = ReferenceSession(call_date=date(2026, 11, 3), timeout_seconds=10)
    try:
        tools = ToolRegistry.with_reference_session(session)
        with KnowledgeService(config, dsn=dsn) as service:
            broker = service.context_broker(tools, call_date=session.call_date)
            for case, query in (
                ("name_table", "AirPure Y có khóa trẻ em không?"),
                ("name_commerce", "AirPure Y có hàng và giá bao nhiêu?"),
                ("unknown_name", "AirPure YZ có khóa trẻ em không?"),
                ("multiple_entities", "AirPure Y và AirPure X có khóa trẻ em không?"),
                ("version_qualifier", "AirPure X bản 2024 giá bao nhiêu?"),
            ):
                prepared = broker.prepare(query)
                observations = []
                if case == "name_commerce":
                    # SKU comes from verified source resolution, not a query→ID rule.
                    sku = prepared["request"].sku_refs[0]
                    for name in ("inventory.check", "pricing.get_quote"):
                        observations.append(broker.execute(prepared, name, {"sku": sku}))
                public = export_knowledge_turn(
                    {
                        "prepared": prepared,
                        "observations": observations,
                        "answer": {"mode": "evidence_only", "text": "", "ttft_ms": None},
                    }
                )
                public["case"] = case
                report["cases"].append(public)
                path.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", "utf-8")
                assert "OPERATIONAL_ERROR" not in prepared["result"].warnings
                if case == "name_table":
                    assert prepared["result"].decision == "answerable"
                    assert "TABLE_ROW_AND_COLUMN_BOUND" in prepared["result"].warnings
                elif case == "name_commerce":
                    assert prepared["sidecar"]["post_tool"]["status"] == "bound_commerce_facts"
                    assert not prepared["sidecar"]["post_tool"]["decision_promoted"]
                else:
                    assert not prepared["request"].sku_refs
                    assert prepared["result"].decision != "answerable"
        report["memory_after"] = memory_fingerprint(dsn)
        report["protected_after"] = protected_hashes()
        assert report["memory_before"] == report["memory_after"]
        assert report["protected_before"] == report["protected_after"]
        report["technical_gate"] = True
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    finally:
        session.close()
        path.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", "utf-8")
    print(
        json.dumps(
            {"report": str(path.relative_to(ROOT)), "technical_gate": report["technical_gate"]}
        )
    )
    return 0 if report["technical_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
