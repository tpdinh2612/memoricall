"""Continuation unit probes: fake ranking/provider are not quality evidence."""
# ruff: noqa: F811 -- pytest fixture re-exports

import json
from pathlib import Path

import pytest

from src.agent.knowledge import ContextBroker
from src.rag.policy import classify, commerce_claims, initial_decision, table_claims
from tests.rag.test_r4 import engine, request
from tests.rag.test_stage_b import FakeService, backend, compiled  # noqa: F401


@pytest.mark.parametrize(
    "text,status",
    [
        ("AirPure Y có khóa trẻ em không?", "unique"),
        ("airpure y có khóa trẻ em không?", "unique"),
        ("AirPure có khóa trẻ em?", "unresolved"),
        ("AirPure Y và AirPure X khác nhau gì?", "ambiguous"),
        ("AirPure YZ có khóa trẻ em không?", "unresolved"),
        ("AirPure Y Pro có khóa trẻ em?", "unresolved"),
        ("AirPure X bản 2024 giá bao nhiêu?", "unresolved"),
        ("Màng lọc cho AirPure Y có hàng không?", "unresolved"),
    ],
)
def test_catalog_name_resolution_uses_source(text, status):
    from src.agent.knowledge import resolve_catalog_subject

    root = Path(__file__).resolve().parents[2]
    data = json.loads((root / "catalog/products.json").read_text("utf-8"))
    result = resolve_catalog_subject(text, {"items": data["products"]})
    assert result["status"] == status
    if status == "unique":
        assert result["sku"] == "SKU-AP-Y"
        assert "có khóa" in result["canonical_query"].lower()


def test_friendly_name_broker_preserves_predicates_and_source(backend):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    out = broker.prepare("AirPure Y có hàng và giá bao nhiêu?")
    assert out["request"].sku_refs == ["SKU-AP-Y"]
    assert out["request"].query_redacted == "SKU-AP-Y có hàng và giá bao nhiêu?"
    assert out["sidecar"]["name_resolution"]["catalog_snapshot_hash"]
    assert out["sidecar"]["sources"]["sku_refs"]["tool"] == "catalog.search"
    broker.execute(out, "inventory.check", {"sku": "SKU-AP-Y"})
    broker.execute(out, "pricing.get_quote", {"sku": "SKU-AP-Y"})
    assert out["sidecar"]["post_tool"]["status"] == "bound_commerce_facts"


def test_cod_collects_distinct_time_and_confirmation_claims(compiled):
    result, trace = engine(compiled, first=("QT-01", "VC-05")).search(
        request("Đơn COD 3 triệu khách không nghe máy xác nhận thì bao lâu bị hủy?")
    )
    assert {"QT-01", "VC-05"} <= set(result.retrieved_chunk_ids)
    assert {"cod_confirmation", "cod_contact_window"} <= set(trace["covered_claims"])


@pytest.mark.parametrize(
    "query",
    [
        "Xiaomi 4 Pro có hàng hiện tại chưa?",
        "Sản phẩm hết hàng, nên trả lời khách bao giờ có hàng thế nào?",
        "SKU-AP-Y hết hàng không?",
        "SKU-AP-X còn hàng không và giá bao nhiêu?",
        "Giá SKU-AP-X bao nhiêu, có hàng chưa?",
    ],
)
def test_commerce_intents_preserve_predicates(query):
    req = request(query)
    intent = classify(req)
    assert intent.topic == "stock"
    early = initial_decision(req, intent)
    assert early and "inventory.check" in early[2]
    assert ("pricing.get_quote" in early[2]) == ("price" in commerce_claims(query))


def test_row_column_binding_and_unknown_attribute(compiled):
    req = request("SKU-AP-Y có khóa trẻ em không?", sku_refs=["SKU-AP-Y"])
    result, trace = engine(compiled, first=("SP-AIR-01#c003",)).search(
        req, verified_fields={"sku_refs"}
    )
    assert result.decision == "answerable" and trace["table_witnesses"]
    assert trace["table_witnesses"][0]["cells"]["child_lock"]["value"] == "Có"
    wrong, _ = engine(compiled).search(
        req.model_copy(update={"sku_refs": ["SKU-AP-X"]}), verified_fields={"sku_refs"}
    )
    assert wrong.decision != "answerable"
    unknown, _ = engine(compiled).search(
        request("SKU-AP-Y có khóa trẻ em và bluetooth không?", sku_refs=["SKU-AP-Y"]),
        verified_fields={"sku_refs"},
    )
    assert unknown.decision != "answerable"


@pytest.mark.parametrize(
    "body",
    [
        "| SKU | Khóa trẻ em |\n|---|---|\n| SKU-AP-X | Có |",
        "| SKU | Công suất |\n|---|---|\n| SKU-AP-Y | 40 W |",
        "| SKU | Khóa trẻ em |\n|---|---|\n| SKU-AP-Y | - |",
        "| SKU | Khóa trẻ em |\n|---|---|\n| SKU-AP-Y | Có |\n| SKU-AP-Y | Không |",
    ],
)
def test_unbound_table_cells_are_not_proof(body):
    assert table_claims("SKU-AP-Y có khóa trẻ em?", body, ("child_lock",)) is None


def test_post_tool_facts_bind_subject_and_keep_decision(backend):
    session, tools = backend
    broker = ContextBroker(FakeService(b"k"), tools, b"k", call_date=session.call_date)
    out = broker.prepare("SKU-AP-Y có hàng và giá bao nhiêu?")
    before = out["result"].decision
    broker.execute(out, "pricing.get_quote", {"sku": "SKU-AP-X"})
    broker.execute(out, "inventory.check", {"sku": "SKU-AP-Y"})
    assert out["sidecar"]["post_tool"]["missing_claims"] == ["price"]
    broker.execute(out, "pricing.get_quote", {"sku": "SKU-AP-Y"})
    assert out["sidecar"]["post_tool"]["status"] == "bound_commerce_facts"
    assert out["result"].decision == before
    assert out["sidecar"]["post_tool"]["all_query_claims_proven"] is False


@pytest.mark.parametrize(
    "query",
    [
        "Đổi màu mà màu mới hết hàng thì sao?",
        "Đổi size mà cỡ cần đổi hết hàng thì hoàn tiền không?",
    ],
)
def test_unavailable_exchange_is_policy_not_live_inventory(query):
    assert classify(request(query)).topic == "returns"


def test_readiness_missing_and_duplicate_are_errors():
    from scripts.rag_c_readiness import assess

    for ids in (["a"], ["a", "a"], ["a", "unknown"]):
        with pytest.raises(ValueError, match="MISSING_DUPLICATE_OR_UNKNOWN"):
            assess(
                {"validation_executed": 0, "trials": [{"rows": [{"qid": q} for q in ids]}]},
                ["a", "b"],
                {},
            )
