"""Check real provider function-call envelopes without network or database access."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

import httpx

from scripts.ingest_live_data import _chunks
from src.agent.live_system import (
    LiveSystemAgent,
    ModelConfig,
    NativeToolModel,
    _gemini_tools,
    _live_facts,
    _needs_query_normalization,
    _safe_external_text,
)


class ProtocolTests(unittest.TestCase):
    def test_typo_query_uses_llm_normalization_for_policy_search(self):
        self.assertTrue(_needs_query_normalization("cash trả hnang"))
        self.assertTrue(_needs_query_normalization("thơi tiet hom nay ntn"))
        seen = []
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or
                                      {"decision": "answerable", "chunks": [{"id": "DT-07"}]})
        agent.llm = SimpleNamespace(
            normalize_query=lambda text: "cách trả hàng",
            run=lambda prompt, callback: ("Xem chính sách DT-07.", []),
        )
        result = agent.act({"safe_text": "cash trả hnang", "prompt": "{}",
                            "confirm_order": False})
        self.assertEqual(seen[0], ("policy_search", {"query": "cách trả hàng"}))
        self.assertTrue(result["query_normalized"])

    def test_weather_typo_never_invents_live_weather(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(
            normalize_query=lambda text: "thời tiết hôm nay như thế nào",
            run=lambda *_: self.fail("weather has no provider tool"),
        )
        result = agent.act({"safe_text": "thơi tiet hom nay ntn", "prompt": "{}",
                            "confirm_order": False})
        self.assertEqual(result["path"], "unsupported")
        self.assertIn("chưa có dữ liệu thời tiết", result["answer"])

    def test_weather_typo_without_normalizer_still_avoids_live_weather_claim(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(
            normalize_query=lambda *_: (_ for _ in ()).throw(httpx.ConnectError("offline")),
            run=lambda *_: self.fail("weather has no provider tool"),
        )
        result = agent.act({"safe_text": "thơi tiet hom nay ntn", "prompt": "{}",
                            "confirm_order": False})
        self.assertEqual(result["path"], "unsupported")
        self.assertIn("chưa có dữ liệu thời tiết", result["answer"])

    def test_gemini_stream_measures_first_answer_text_after_tool(self):
        model = NativeToolModel(ModelConfig("gemini", "gemini-2.5-flash", "test-key"))
        replies = iter([
            {"candidates": [{"content": {"parts": [
                {"functionCall": {"name": "catalog_search", "args": {"query": "giày"}}}]}}]},
            {"candidates": [{"content": {"parts": [{"text": "Mẫu "}]}}]},
            {"candidates": [{"content": {"parts": [{"text": "HikePro."}]}}]},
        ])

        def handler(request):
            self.assertIn("streamGenerateContent?alt=sse", str(request.url))
            first = next(replies)
            chunks = [first]
            if "text" in first["candidates"][0]["content"]["parts"][0]:
                chunks.append(next(replies))
            return httpx.Response(200, text="".join(
                "data: " + json.dumps(chunk) + "\n\n" for chunk in chunks
            ))

        model.client = httpx.Client(transport=httpx.MockTransport(handler))
        answer, calls = model.run("Hỏi giá đôi giày đó", lambda *_: {"items": []})
        self.assertEqual(answer, "Mẫu HikePro.")
        self.assertEqual(calls[0]["name"], "catalog_search")
        self.assertIsNotNone(model.first_token_at)

    def test_openai_stream_uses_completed_response_and_text_delta(self):
        model = NativeToolModel(ModelConfig("openai", "gpt-test", "test-key"))
        completed = {"output": [{"type": "message", "content": [
            {"type": "output_text", "text": "Đã kiểm tra."}]}]}

        def handler(request):
            self.assertTrue(json.loads(request.content)["stream"])
            events = [
                {"type": "response.output_text.delta", "delta": "Đã"},
                {"type": "response.completed", "response": completed},
            ]
            return httpx.Response(200, text="".join(
                "data: " + json.dumps(event) + "\n\n" for event in events
            ))

        model.client = httpx.Client(transport=httpx.MockTransport(handler))
        answer, calls = model.run("Chào", lambda *_: {})
        self.assertEqual(answer, "Đã kiểm tra.")
        self.assertEqual(calls, [])
        self.assertIsNotNone(model.first_token_at)

    def test_simple_and_memory_paths_do_not_call_provider(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(run=lambda *args: self.fail("provider called"))
        agent.tools = SimpleNamespace(execute=lambda *args: self.fail("tool called"))
        base = {"prompt": "{}", "confirm_order": False, "history": []}
        self.assertEqual(agent.act({**base, "safe_text": "Xin chào"})["path"], "simple")
        state = {**base, "safe_text": "Diện tích phòng trước tôi đã nói là bao nhiêu?",
                 "profile_facts": {"room_area_m2": "25"}}
        self.assertIn("25 m²", agent.act(state)["answer"])
        self.assertEqual(agent.act(state)["path"], "memory")

    def test_exact_sku_price_uses_business_tool_snapshot(self):
        calls = []
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(run=lambda *args: self.fail("provider called"))

        def execute(name, args):
            calls.append(name)
            if name == "catalog_search":
                return {"items": [{"sku": "SKU-AP-X", "name": "AirPure X",
                                   "price_vnd": 4890000, "price_as_of": "2026-10-15"}]}
            return {"found": False}

        agent.tools = SimpleNamespace(execute=execute)
        agent.mcp_catalog = SimpleNamespace(execute=execute)
        result = agent.act({"prompt": "{}", "safe_text": "Giá SKU-AP-X bao nhiêu?",
                            "confirm_order": False})
        self.assertEqual(result["path"], "business_tool")
        self.assertEqual(calls, ["catalog_search"])
        self.assertIn("snapshot", result["answer"])
        self.assertIn("chưa xác minh giá hôm nay", result["answer"])

    def test_changed_preference_uses_complex_path(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        seen = []
        agent.llm = SimpleNamespace(run=lambda prompt, callback: (seen.append(prompt) or "Đã hiểu.", []))
        agent.tools = SimpleNamespace(execute=lambda name, args: {})
        result = agent.act({"prompt": "{}", "safe_text": "Tôi đổi ý, diện tích phòng trước là 25 m², giờ 30 m²",
                            "profile_facts": {"room_area_m2": "25"}, "confirm_order": False})
        self.assertEqual(result["path"], "complex")
        self.assertEqual(len(seen), 1)

    def test_human_request_creates_ticket_before_claiming_handoff(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(run=lambda *_: self.fail("provider called"))
        agent.tools = SimpleNamespace(execute=lambda name, args: {
            "handoff_id": "ticket-1", "status": "pending",
        })
        state = {"prompt": "{}", "safe_text": "Cho tôi gặp nhân viên",
                 "confirm_order": False}
        result = agent.act(state)
        self.assertEqual(result["path"], "handoff")
        self.assertEqual(result["calls"][0]["name"], "handoff_create")
        self.assertIn("đã ghi nhận", result["answer"])
        agent.tools = SimpleNamespace(execute=lambda name, args: {"error": "database_unavailable"})
        failed = agent.act(state)
        self.assertIn("chưa tạo được", failed["answer"])

    def test_followup_room_recommendation_uses_current_catalog_evidence(self):
        seen = []
        catalog = {"items": [{"sku": "SKU-AP-X", "name": "Máy lọc không khí AirPure X",
                              "room_area_m2": 25, "description": "25, chế độ ngủ",
                              "price_vnd": 4890000, "price_as_of": "2026-10-15"}]}
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or catalog)
        agent.mcp_catalog = agent.tools

        def respond(prompt, callback):
            payload = json.loads(prompt)
            self.assertEqual(payload["verified_catalog_search"], catalog)
            return "AirPure X phù hợp phòng 25m², có chế độ ngủ; giá snapshot 4.890.000đ.", []

        agent.llm = SimpleNamespace(run=respond)
        question = "25m vuông thì nên chọn loại nào nhỉ?"
        result = agent.act({"safe_text": question, "prompt": "{}", "history": [
            {"customer": "Máy lọc không khí cho phòng ngủ", "agent": "Có AirPure X và Y."}],
            "confirm_order": False})
        self.assertEqual(_live_facts(question)["room_area_m2"], "25")
        self.assertEqual(seen, [("catalog_search", {"query": "Máy lọc không khí"})])
        final = agent.respond({"answer": result["answer"], "calls": result["calls"]})
        self.assertIn("AirPure X", final["answer"])
        self.assertNotIn("Vui lòng cho tôi mã sản phẩm", final["answer"])

    def test_return_policy_is_prefetched_with_original_redacted_question(self):
        seen = []
        evidence = {"decision": "answerable", "chunks": [{"id": "DT-07", "source": "policy/chinh-sach-doi-tra.md", "text": "Khách gọi hotline hoặc nhắn Zalo OA."}]}
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or evidence)

        def respond(prompt, callback):
            payload = json.loads(prompt)
            assert payload["verified_policy_search"] == evidence
            return "Hãy gọi hotline hoặc nhắn Zalo OA. Nguồn: DT-07.", []

        agent.llm = SimpleNamespace(run=respond)
        question = "xin chào tui muốn hỏi về cách hoàn hàng"
        result = agent.act({"safe_text": question, "prompt": "{}", "confirm_order": False})
        self.assertEqual(seen, [("policy_search", {"query": question})])
        self.assertEqual(result["calls"][0]["result"], evidence)

    def test_warranty_policy_is_prefetched(self):
        seen = []
        evidence = {"decision": "answerable", "chunks": [{"id": "BH-01",
                     "source": "policy/chinh-sach-bao-hanh.md",
                     "text": "Máy lọc không khí AirPure, Samsung: 24 tháng."}]}
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or evidence)

        def respond(prompt, callback):
            payload = json.loads(prompt)
            assert payload["verified_policy_search"] == evidence
            return "AirPure được bảo hành 24 tháng theo BH-01.", []

        agent.llm = SimpleNamespace(run=respond)
        question = "tui muốn hỏi về thời hạn bảo hành của Máy lọc không khí AirPure"
        result = agent.act({"safe_text": question, "prompt": "{}", "confirm_order": False})
        self.assertEqual(seen, [("policy_search", {"query": question})])
        self.assertEqual(result["calls"][0]["result"], evidence)

    def test_normalize_query_accepts_provider_json(self):
        model = NativeToolModel(ModelConfig("gemini", "gemini-2.5-flash", "test-key"))
        model._post = lambda url, headers, body: {
            "candidates": [{"content": {"parts": [
                {"text": '{"query":"Thời hạn bảo hành của máy lọc không khí AirPure là bao lâu?"}'}
            ]}}]
        }
        assert model.normalize_query("tui mún hỏi bao hanh may loc AirPure bao lau") == (
            "Thời hạn bảo hành của máy lọc không khí AirPure là bao lâu?"
        )

    def test_openai_tool_loop(self):
        model = NativeToolModel(ModelConfig("openai", "gpt-6-luna", "test-key"))
        replies = iter([
            {"id": "r1", "output": [{"type": "function_call", "call_id": "c1",
                                      "name": "catalog_search", "arguments": '{"query":"A"}'}]},
            {"id": "r2", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "Đã kiểm tra."}]}]},
        ])
        sent = []

        def fake_post(url, headers, body):
            sent.append(deepcopy(body))
            return next(replies)

        model._stream_post = fake_post
        answer, trace = model.run("hi", lambda name, args: {"items": [args]})
        self.assertEqual(answer, "Đã kiểm tra.")
        self.assertEqual(trace[0]["name"], "catalog_search")
        self.assertFalse(sent[1]["store"])
        self.assertEqual(sent[1]["input"][1]["call_id"], "c1")
        self.assertEqual(sent[1]["input"][2]["call_id"], "c1")

    def test_gemini_tool_loop(self):
        self.assertTrue(all("additionalProperties" not in tool["parameters"]
                            for tool in _gemini_tools()))
        model = NativeToolModel(ModelConfig("gemini", "gemini-2.5-flash", "test-key"))
        replies = iter([
            {"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "policy_search", "args": {"query": "đổi trả"}}}]}}]},
            {"candidates": [{"content": {"role": "model", "parts": [{"text": "Có nguồn."}]}}]},
        ])
        sent = []

        def fake_post(url, headers, body):
            sent.append(deepcopy(body))
            return next(replies)

        model._stream_post = fake_post
        answer, trace = model.run("hi", lambda name, args: {"chunks": []})
        self.assertEqual(answer, "Có nguồn.")
        self.assertEqual(trace[0]["name"], "policy_search")
        self.assertEqual(sent[1]["contents"][-1]["parts"][0]["functionResponse"]["name"],
                         "policy_search")

    def test_redaction_and_chunking(self):
        safe = _safe_external_text("SĐT 0984726714, địa chỉ: 123 Main St.")
        self.assertNotIn("0984726714", safe)
        self.assertNotIn("123 Main", safe)
        self.assertEqual(_chunks("A\n\nB"), ["A\n\nB"])


if __name__ == "__main__":
    unittest.main()
