"""Real BTC tool failure/projection probes, isolated state; no DB, QA or LLM."""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.knowledge import public_observation  # noqa: E402
from src.rag.config import digest  # noqa: E402
from src.tools.registry import ToolRegistry  # noqa: E402
from src.tools.session import ReferenceSession, source_fingerprint  # noqa: E402


def main():
    day = date(2026, 11, 3)
    report = {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "call_date": day.isoformat(),
        "backend": "actual_BTCMockTools_owned_process",
        "backend_hash": source_fingerprint(),
        "provider": "none",
        "qa_count": 0,
        "checks": [],
        "gate": False,
    }
    folder = ROOT / "artifacts/rag/stage-b-20261104"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("tools-" + uuid4().hex + ".json")
    session = ReferenceSession(call_date=day, timeout_seconds=10)
    tools = ToolRegistry.with_reference_session(session)

    def record(name, raw, tool):
        safe = public_observation(tool, raw, call_date=day)
        report["checks"].append(
            {"case": name, "tool": tool, "response_hash": digest(raw), "model_observation": safe}
        )
        return safe

    try:
        promos = json.loads((ROOT / "catalog/promotions.json").read_text("utf-8"))["promotions"]
        expired = next(
            p
            for p in promos
            if p["end"] < day.isoformat() and p["applies_to"][0].startswith("SKU-")
        )
        quote = tools.execute("pricing.get_quote", {"sku": expired["applies_to"][0]})
        safe = record("expired_promo_not_applied", quote, "pricing.get_quote")
        assert expired["promo_code"] in quote["expired_promos"]
        assert expired["promo_code"] not in {p["promo_code"] for p in quote["applied_promos"]}
        assert safe["final_price_vnd"] == quote["final_price_vnd"]
        assert "_internal" not in json.dumps(safe)
        active = {p["promo_code"] for p in promos if p["start"] <= day.isoformat() <= p["end"]}
        assert {p["promo_code"] for p in safe["applied_promos"]} <= active
        assert not {"expired_promos", "ineligible_promos", "not_applied_exclusive"} & safe.keys()

        inventory = tools.execute("inventory.check", {"sku": "SKU-XM-4P"})
        safe = record("inventory_authority_after_historical_forecast", inventory, "inventory.check")
        assert safe["in_stock"] == inventory["in_stock"] and "qty" not in safe
        unknown = tools.execute("inventory.check", {"sku": "SKU-NOT-FOUND"})
        assert record("actual_unknown_sku_error", unknown, "inventory.check").get("error")
        denied = tools.execute("order.status", {"order_id": "OD-KNOWN-BUT-UNAUTHORIZED"})
        assert (
            record("no_order_authorization", denied, "order.status")["error"]
            == "order_access_denied"
        )
        wrong_day = tools.execute("inventory.check", {"sku": "SKU-AP-Y", "on": "2026-01-01"})
        assert (
            record("planner_date_override", wrong_day, "inventory.check")["error"]
            == "call_date_mismatch"
        )
        # Inject stale local identity, without changing any source file or data.
        fingerprint = session.fingerprint
        session.fingerprint = "stale"
        stale = session.invoke("inventory.check", sku="SKU-AP-Y")
        assert (
            record("injected_stale_session_fingerprint", stale, "inventory.check")["error"]
            == "tool_source_changed"
        )
        session.fingerprint = fingerprint
        # Warm actual backend, then enforce an exhausted transport budget. This
        # does not claim the tiny reference function had already started; the
        # separate controlled slow-worker unit test proves in-flight termination.
        session.timeout_seconds = 0.000001
        started = monotonic()
        timeout = session.invoke("inventory.check", sku="SKU-AP-Y")
        elapsed = round((monotonic() - started) * 1000)
        assert (
            record("real_reference_transport_deadline", timeout, "inventory.check")["error"]
            == "timeout"
        )
        assert session._process is None
        assert (
            session.invoke("inventory.check", sku="SKU-AP-Y")["error"]
            == "backend_session_unavailable"
        )
        report["deadline_probe"] = {
            "budget_seconds": session.timeout_seconds,
            "elapsed_ms": elapsed,
            "worker_terminated": True,
            "session_quarantined": True,
            "inflight_started": "not_claimed",
        }
        report["gate"] = True
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    finally:
        session.close()
        path.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", "utf-8")
    print(json.dumps({"report": str(path.relative_to(ROOT)), "gate": report["gate"]}))
    return 0 if report["gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
