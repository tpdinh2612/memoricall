"""Fake ranking policy tests; source/calendar/compiler are real local inputs."""
# ruff: noqa: F811

from datetime import date

import pytest

from src.rag.models import CorpusError
from src.rag.promotions import PromotionCalendar
from tests.rag.test_r4 import compiled, engine  # noqa: F401
from tests.rag.test_r4 import request as base_request


def request(query, *, call_date):
    return base_request(query).model_copy(update={"call_date": call_date})


@pytest.mark.parametrize(
    "query,parents",
    [
        ("Khuyến mãi hết hạn thì giá đã báo có được giữ không?", {"KM-01"}),
        ("Có được cộng dồn khuyến mãi không?", {"KM-03"}),
        ("Quà tặng có cộng với chương trình miễn ship không?", {"KM-03", "KM-07"}),
        ("Thu cũ đổi mới có điều kiện gì?", {"KM-09"}),
        ("Quà tặng kèm hết hàng thì xử lý thế nào?", {"KM-07"}),
        ("Khuyến mãi theo vùng dựa đầu số hay địa chỉ?", {"KM-08"}),
    ],
)
def test_promotion_guidance_is_conditional_not_eligibility(compiled, query, parents):
    result, trace = engine(compiled).search(request(query, call_date=date(2026, 10, 15)))
    assert parents <= set(result.retrieved_chunk_ids)
    assert result.decision == "needs_clarification"
    assert "pricing.get_quote" in result.required_tools
    assert "PROMOTION_GUIDANCE_NOT_ELIGIBILITY" in result.warnings
    assert not trace["all_query_claims_proven"]


@pytest.mark.parametrize("day", [date(2026, 10, 1), date(2026, 11, 1)])
def test_program_examples_outside_catalog_window_are_not_exported(compiled, day):
    result, _ = engine(compiled, ("KM-04", "KM-09")).search(
        request("Thu cũ đổi mới chọn chương trình có lợi nhất thế nào?", call_date=day)
    )
    assert not {"KM-04", "KM-09"} & set(result.retrieved_chunk_ids)
    assert result.decision != "answerable"


def test_future_promo_and_internal_rates_never_enter_guidance(compiled):
    for q in ("Khuyến mãi 11/11 có quà gì?", "Khuyến mãi được giảm thêm ngoài chương trình không?"):
        result, _ = engine(compiled).search(request(q, call_date=date(2026, 10, 15)))
        text = str(result.model_view())
        assert "KM-02" not in result.retrieved_chunk_ids
        assert not any(x in text for x in ("90%", "80%", "92%", "Giảm 15%"))
        assert result.decision != "answerable"


def test_calendar_hash_mismatch_fails_before_export(compiled, tmp_path):
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "promotions.json").write_text('{"promotions": []}', encoding="utf-8")
    with pytest.raises(CorpusError, match="PROMOTION_SOURCE_CHANGED"):
        PromotionCalendar(
            tmp_path, compiled.registry.rules["promotion_guidance"], compiled.projections
        )


def test_calendar_does_not_guess_unreviewed_parent(compiled):
    assert not compiled.promotion_calendar.permits_guidance("KM-02", date(2026, 11, 11))
    assert not compiled.promotion_calendar.permits_guidance("FAKE-01", date(2026, 10, 15))


def test_calendar_boundaries_are_inclusive(compiled):
    assert compiled.promotion_calendar.permits_guidance("KM-09", date(2026, 10, 5))
    assert compiled.promotion_calendar.permits_guidance("KM-09", date(2026, 10, 30))
    assert not compiled.promotion_calendar.permits_guidance("KM-09", date(2026, 10, 31))
