"""Route business requests through validated processor output, without provider access."""

from datetime import date
from types import SimpleNamespace

import pytest

from src.agent.live_system import LiveSystemAgent, ModelConfig, NativeToolModel
from src.agent.query_routing import QueryRoute, validate_route
from src.rag.policy import scope_supported


def route(query: str, intent: str, path: str, history=None) -> QueryRoute:
    return validate_route({"normalized_query": query, "rewritten_query": query,
                           "intent": intent, "path": path, "entities": {}},
                          original=query, history=history or [], today=date.today())


def test_rewrite_cannot_invent_sku():
    with pytest.raises(ValueError, match="INVENTED_IDENTIFIER"):
        validate_route({"normalized_query": "giày", "rewritten_query": "giày SKU-FAKE-1",
                        "intent": "catalog", "path": "complex", "entities": {}},
                       original="giày", history=[], today=date.today())


def test_rewrite_cannot_drop_customer_size():
    with pytest.raises(ValueError, match="DROPPED_IDENTIFIER"):
        validate_route({"normalized_query": "giày size 41", "rewritten_query": "giày",
                        "intent": "catalog", "path": "complex", "entities": {}},
                       original="giày size 41", history=[], today=date.today())


def test_order_request_cannot_enter_fast_path():
    assert route("đặt hàng giúp tôi", "order", "fast").path == "complex"


def test_short_confirmation_uses_pending_order_state():
    result = validate_route({"normalized_query": "OK em", "rewritten_query": "OK em",
                             "intent": "greeting", "path": "fast", "entities": {}},
                            original="OK em", history=[], today=date.today(),
                            active_intent="order")
    assert result.path == "complex"


def test_spoken_phone_must_be_masked_before_provider_output():
    from src.agent.live_system import _safe_external_text

    spoken = "gọi không chín không một hai ba bốn năm sáu bảy"
    safe = _safe_external_text(spoken)
    assert "không chín không" not in safe
    with pytest.raises(ValueError, match="PII_UNMASKED"):
        validate_route({"normalized_query": spoken, "rewritten_query": spoken,
                        "intent": "other", "path": "complex", "entities": {}},
                       original=safe, history=[], today=date.today())


def test_published_internal_holiday_is_policy_not_restricted_internal_data():
    holiday = route("ngày nghỉ nội bộ của shop", "policy", "fast")
    assert holiday.intent == "policy" and holiday.path == "fast"
    from src.contracts.knowledge import KnowledgeRequest
    from src.rag.policy import classify
    intent = classify(KnowledgeRequest(knowledge_schema_version="knowledge/1.0",
                                      request_id="holiday-regression",
                                      query_redacted="ngày nghỉ nội bộ của shop",
                                      call_date=date.today()))
    body = ("Ngày nghỉ nội bộ Q4/2026: toàn công ty nghỉ, "
            "tổng đài không hoạt động. Hẹn gọi lại ngày kế tiếp.")
    assert scope_supported("ngày nghỉ nội bộ của shop", body, intent)
    assert route("giá sàn nội bộ", "policy", "fast").path == "complex"


def test_out_of_scope_has_no_second_llm_call():
    agent = LiveSystemAgent.__new__(LiveSystemAgent)
    agent.llm = SimpleNamespace(run=lambda *_: pytest.fail("unexpected answer model"))
    result = agent.act({"safe_text": "thời tiết hôm nay", "prompt": "{}",
                        "route": route("thời tiết hôm nay", "other", "out_of_scope"),
                        "confirm_order": False})
    assert result["path"] == "out_of_scope"


def test_verified_policy_fast_path_uses_projected_tool_evidence():
    agent = LiveSystemAgent.__new__(LiveSystemAgent)
    agent.llm = SimpleNamespace(run=lambda *_: pytest.fail("unexpected answer model"))
    agent.tools = SimpleNamespace(execute=lambda name, args: {
        "decision": "answerable", "chunks": [{"id": "DT-07#c001",
        "source": "policy/chinh-sach-doi-tra.md", "text": "Điều kiện trả hàng trong 7 ngày."}]})
    result = agent.act({"safe_text": "điều kiện trả hàng", "prompt": "{}",
                        "route": route("điều kiện trả hàng", "policy", "fast"),
                        "confirm_order": False})
    assert result["path"] == "fast_policy"
    assert "DT-07#c001" in result["answer"]


def test_provider_processor_is_one_request_with_full_context():
    model = NativeToolModel(ModelConfig("gemini", "gemini-2.5-flash", "fake"))
    seen = []

    def post(url, headers, body):
        seen.append(body)
        return {"candidates": [{"content": {"parts": [{"text":
                '{"normalized_query":"đổi trả","rewritten_query":"đổi trả",'
                '"intent":"policy","path":"fast","entities":{}}'}]}}]}

    model._post = post
    output = model.process_query({"query": "đổi trả", "active_intent": "policy",
                                  "entities": {}, "recent_turns": []})
    assert len(seen) == 1
    assert output["intent"] == "policy"
    assert "active_intent" in seen[0]["contents"][0]["parts"][0]["text"]
