"""Fake rank ordering isolates COD predicate/decision binding from retrieval."""
# ruff: noqa: F811

import pytest

from src.rag.policy import Intent, covered_facets
from tests.rag.test_r4 import compiled, engine, request  # noqa: F401


@pytest.mark.parametrize(
    "source",
    [
        "Mọi đơn COD trên 2.000.000đ phải được nhân viên gọi xác nhận trước khi giao.",
        "Đơn dưới 500.000đ có phí giao hàng; khách có thể thanh toán COD.",
    ],
)
def test_currency_threshold_without_cod_acceptance_is_not_cod_limit(source):
    assert not covered_facets(source, Intent("payment", facets=("cod_limit",)))


@pytest.mark.parametrize("first", [("QT-01", "VC-03"), ("VC-03", "QT-01")])
def test_cod_limit_dependencies_and_tool_are_rank_independent(compiled, first):
    result, trace = engine(compiled, first).search(request("COD tối đa 12 triệu được không?"))
    assert result.decision == "needs_clarification"
    assert result.required_tools == ["pricing.get_quote"]
    assert {"VC-03", "CL-03", "QT-01"} <= set(result.retrieved_chunk_ids)
    assert trace["ranking"][0]["chunk_id"] == first[0]
